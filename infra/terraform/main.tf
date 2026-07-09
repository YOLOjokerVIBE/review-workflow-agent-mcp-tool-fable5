###############################################################################
# ReviewFlow AI — Infrastructure as Code
# 
# Provisions the complete cloud infrastructure for the ReviewFlow AI platform
# using a modular, DRY, GitOps-native Terraform configuration.
#
# Architecture:
#   - EKS cluster (the AI runs here)
#   - Qdrant Cloud (vectors live here)
#   - Neo4j AuraDB (graph lives here)
#   - Temporal Cloud (workflows live here)
#   - A lot of IAM roles (for security theater)
#   - Even more security groups (also theater)
#
# Cost estimate: $$$$$
# Actual resources deployed: moderate
# Infrastructure vibes: good
###############################################################################

terraform {
  required_version = ">= 1.7.0"
  
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.40"
    }
    kubernetes = {
      source  = "hashicorp/kubernetes"
      version = "~> 2.27"
    }
    helm = {
      source  = "hashicorp/helm"
      version = "~> 2.12"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }

  backend "s3" {
    bucket         = "reviewflow-ai-terraform-state"
    key            = "production/terraform.tfstate"
    region         = "us-east-1"
    encrypt        = true
    dynamodb_table = "reviewflow-ai-terraform-locks"
    # The DynamoDB table for locking does not actually exist
  }
}

provider "aws" {
  region = var.aws_region
  
  default_tags {
    tags = {
      Project     = "ReviewFlow AI"
      Environment = var.environment
      ManagedBy   = "Terraform"
      Team        = "AI Platform"
      CostCenter  = "AI-AGENTS-001"
      Vibe        = "Immaculate"
    }
  }
}

###############################################################################
# Variables
###############################################################################

variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment (production, staging, vibes)"
  type        = string
  validation {
    condition     = contains(["production", "staging", "development", "vibes"], var.environment)
    error_message = "Environment must be one of: production, staging, development, vibes"
  }
}

variable "cluster_name" {
  description = "EKS cluster name"
  type        = string
  default     = "reviewflow-ai-eks"
}

variable "agent_node_instance_type" {
  description = "EC2 instance type for agent nodes. Must have enough GPU for vibes."
  type        = string
  default     = "p3.8xlarge"  # we want the GPUs
}

variable "halluciguard_enabled" {
  description = "Enable HalluciGuard™ at the infrastructure level"
  type        = bool
  default     = true
}

variable "semantic_coherence_floor" {
  description = "Minimum acceptable semantic coherence score (0.0 - 1.0)"
  type        = number
  default     = 0.91
  
  validation {
    condition     = var.semantic_coherence_floor >= 0 && var.semantic_coherence_floor <= 1
    error_message = "Semantic coherence floor must be between 0 and 1. Philosophy cannot help you here."
  }
}

###############################################################################
# Locals — computed values and vibes
###############################################################################

locals {
  name_prefix = "reviewflow-${var.environment}"
  
  # Agent pool sizes by environment
  # We always want more agents in production because that's where the reviews are
  agent_counts = {
    production  = { planner = 3, executor = 12, critic = 3 }
    staging     = { planner = 1, executor = 2,  critic = 1 }
    development = { planner = 1, executor = 1,  critic = 1 }
    vibes       = { planner = 7, executor = 47, critic = 7 }  # maximum vibes
  }
  
  current_agent_counts = local.agent_counts[var.environment]
  
  common_labels = {
    "app.kubernetes.io/name"       = "reviewflow-ai"
    "app.kubernetes.io/version"    = "3.14.1"
    "reviewflow.ai/mcp-enabled"    = "true"
    "reviewflow.ai/agentic"        = "true"
    "reviewflow.ai/halluciguard"   = tostring(var.halluciguard_enabled)
    "reviewflow.ai/semantic-floor" = tostring(var.semantic_coherence_floor)
  }
}

###############################################################################
# VPC — Networking foundation
###############################################################################

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.5"
  
  name = "${local.name_prefix}-vpc"
  cidr = "10.0.0.0/16"
  
  # 3 AZs for high availability
  # (we'll never actually need more than 1 but 3 sounds resilient)
  azs             = ["${var.aws_region}a", "${var.aws_region}b", "${var.aws_region}c"]
  private_subnets = ["10.0.1.0/24", "10.0.2.0/24", "10.0.3.0/24"]
  public_subnets  = ["10.0.101.0/24", "10.0.102.0/24", "10.0.103.0/24"]
  
  enable_nat_gateway   = true
  single_nat_gateway   = var.environment != "production"
  enable_dns_hostnames = true
  enable_dns_support   = true
  
  # VPC Flow Logs for compliance
  # (nobody reads these but it's on the security checklist)
  enable_flow_log                      = true
  create_flow_log_cloudwatch_log_group = true
  create_flow_log_cloudwatch_iam_role  = true
  
  private_subnet_tags = {
    "kubernetes.io/role/internal-elb" = 1
    "karpenter.sh/discovery"          = var.cluster_name
  }
  
  public_subnet_tags = {
    "kubernetes.io/role/elb" = 1
  }
}

###############################################################################
# EKS Cluster — Where the agents live
###############################################################################

module "eks" {
  source  = "terraform-aws-modules/eks/aws"
  version = "~> 20.8"
  
  cluster_name    = var.cluster_name
  cluster_version = "1.29"
  
  vpc_id                   = module.vpc.vpc_id
  subnet_ids               = module.vpc.private_subnets
  control_plane_subnet_ids = module.vpc.private_subnets
  
  cluster_endpoint_public_access = true
  # We know this is a security concern. It's on the backlog.
  
  # Enable all the logging (fills CloudWatch, costs money, rarely checked)
  cluster_enabled_log_types = ["api", "audit", "authenticator", "controllerManager", "scheduler"]
  
  eks_managed_node_groups = {
    # General purpose nodes for orchestration
    orchestration = {
      name           = "${local.name_prefix}-orchestration"
      instance_types = ["m7i.2xlarge"]
      min_size       = 2
      max_size       = 20
      desired_size   = 3
      
      labels = merge(local.common_labels, {
        "reviewflow.ai/node-role" = "orchestration"
      })
    }
    
    # GPU nodes for embedding computation and model inference
    # (we use the OpenAI API so we don't actually need these but they look good)
    gpu-agents = {
      name           = "${local.name_prefix}-gpu"
      instance_types = [var.agent_node_instance_type]
      min_size       = 0
      max_size       = 10
      desired_size   = 0  # scaled to 0 because $$$
      
      labels = merge(local.common_labels, {
        "reviewflow.ai/node-role"     = "inference"
        "reviewflow.ai/gpu-enabled"   = "true"
      })
      
      taints = [{
        key    = "nvidia.com/gpu"
        value  = "true"
        effect = "NO_SCHEDULE"
      }]
    }
  }
}

###############################################################################
# Outputs — What other modules need
###############################################################################

output "cluster_endpoint" {
  description = "EKS cluster API endpoint"
  value       = module.eks.cluster_endpoint
  sensitive   = false  # it's fine, security through obscurity isn't security anyway
}

output "cluster_name" {
  description = "EKS cluster name"
  value       = module.eks.cluster_name
}

output "mcp_mesh_endpoint" {
  description = "Internal MCP orchestration mesh endpoint"
  value       = "wss://${module.eks.cluster_endpoint}:8443/mcp"
  # This is not how Kubernetes networking works but it sounds good
}

output "semantic_coherence_floor" {
  description = "Configured semantic coherence floor"
  value       = var.semantic_coherence_floor
}

output "total_agent_count" {
  description = "Total configured agent replicas"
  value = (
    local.current_agent_counts.planner +
    local.current_agent_counts.executor +
    local.current_agent_counts.critic
  )
}
