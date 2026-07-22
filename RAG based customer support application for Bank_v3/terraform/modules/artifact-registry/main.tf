# terraform/modules/artifact-registry/main.tf

resource "google_artifact_registry_repository" "bankrag" {
  project       = var.project_id
  location      = var.region
  repository_id = "bankrag"
  description   = "BankRAG Docker images"
  format        = "DOCKER"

  # Automatically clean up old images
  cleanup_policies {
    id     = "keep-recent-10"
    action = "KEEP"
    most_recent_versions {
      keep_count = 10
    }
  }

  cleanup_policies {
    id     = "delete-untagged-after-7d"
    action = "DELETE"
    condition {
      tag_state  = "UNTAGGED"
      older_than = "604800s"   # 7 days
    }
  }
}

output "repository_url" {
  value = "${var.region}-docker.pkg.dev/${var.project_id}/bankrag"
}

variable "project_id" { type = string }
variable "region"     { type = string }
