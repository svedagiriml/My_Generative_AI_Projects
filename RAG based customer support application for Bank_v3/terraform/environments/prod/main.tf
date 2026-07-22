# terraform/environments/prod/main.tf
terraform {
  required_version = ">= 1.8"
  required_providers {
    google      = { source = "hashicorp/google";      version = "~> 5.0" }
    google-beta = { source = "hashicorp/google-beta"; version = "~> 5.0" }
  }
  backend "gcs" {}
}

provider "google"      { project = var.project_id; region = var.region }
provider "google-beta" { project = var.project_id; region = var.region }

resource "google_project_service" "apis" {
  for_each = toset([
    "container.googleapis.com", "artifactregistry.googleapis.com",
    "secretmanager.googleapis.com", "compute.googleapis.com",
    "iam.googleapis.com", "cloudresourcemanager.googleapis.com",
  ])
  project            = var.project_id
  service            = each.key
  disable_on_destroy = false
}

module "vpc" {
  source     = "../../modules/vpc"
  project_id = var.project_id
  region     = var.region
  prefix     = "bankrag-prod"
}

module "artifact_registry" {
  source     = "../../modules/artifact-registry"
  project_id = var.project_id
  region     = var.region
}

module "gke" {
  source              = "../../modules/gke"
  project_id          = var.project_id
  region              = var.region
  environment         = "prod"
  network_name        = module.vpc.network_name
  subnet_name         = module.vpc.subnet_name
  pods_range_name     = module.vpc.pods_range_name
  services_range_name = module.vpc.services_range_name
  master_cidr         = "172.16.1.0/28"
  depends_on          = [google_project_service.apis]
}

module "secrets" {
  source            = "../../modules/secret-manager"
  project_id        = var.project_id
  langsmith_api_key = var.langsmith_api_key
  ollama_url        = var.ollama_url
}

output "cluster_name"  { value = module.gke.cluster_name }
output "registry_url"  { value = module.artifact_registry.repository_url }

variable "project_id"        { type = string }
variable "region"            { type = string; default = "asia-south1" }
variable "langsmith_api_key" { type = string; sensitive = true; default = "" }
variable "ollama_url"        { type = string; default = "http://ollama-svc:11434" }
