# terraform/modules/secret-manager/main.tf
# Stores sensitive config as GCP Secrets — mounted into K8s pods via CSI driver

locals {
  secrets = {
    "bankrag-langsmith-key"    = var.langsmith_api_key
    "bankrag-ollama-url"       = var.ollama_url
  }
}

resource "google_secret_manager_secret" "bankrag_secrets" {
  for_each  = local.secrets
  project   = var.project_id
  secret_id = each.key

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "bankrag_secret_versions" {
  for_each    = local.secrets
  secret      = google_secret_manager_secret.bankrag_secrets[each.key].id
  secret_data = each.value
}

variable "project_id"        { type = string }
variable "langsmith_api_key" { type = string; sensitive = true; default = "" }
variable "ollama_url"        { type = string; default = "http://ollama-svc:11434" }

output "secret_names" { value = { for k, v in local.secrets : k => google_secret_manager_secret.bankrag_secrets[k].name } }
