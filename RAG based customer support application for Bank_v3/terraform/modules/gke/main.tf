# terraform/modules/gke/main.tf
# ── GKE Autopilot Cluster for BankRAG ─────────────────────────────────────
#
# WHY AUTOPILOT over Standard?
#   - No node pool management: Google provisions/scales nodes automatically
#   - Per-pod billing: pay only for what Pods actually consume (CPU/memory)
#   - Built-in security hardening (Workload Identity, shielded nodes)
#   - Ideal for variable-load RAG workloads (embedding bursts, idle periods)
#
# For PROD with GPU nodes (local Ollama), switch to Standard with a
# dedicated GPU node pool (see commented block at bottom).

resource "google_container_cluster" "bankrag" {
  name     = "${var.prefix}-${var.environment}"
  location = var.region
  project  = var.project_id

  # Autopilot manages node pools automatically
  enable_autopilot = true

  network    = var.network_name
  subnetwork = var.subnet_name

  ip_allocation_policy {
    cluster_secondary_range_name  = var.pods_range_name
    services_secondary_range_name = var.services_range_name
  }

  # Private cluster — nodes have no public IPs
  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false           # keep public control plane
    master_ipv4_cidr_block  = var.master_cidr # e.g. "172.16.0.0/28"
  }

  # Workload Identity — pods authenticate to GCP APIs without SA key files
  workload_identity_config {
    workload_pool = "${var.project_id}.svc.id.goog"
  }

  # Release channel — REGULAR gets stable updates every ~3 months
  release_channel {
    channel = var.environment == "prod" ? "STABLE" : "REGULAR"
  }

  # Cluster addons
  addons_config {
    http_load_balancing {
      disabled = false     # GKE Ingress (for external ALB)
    }
    horizontal_pod_autoscaling {
      disabled = false     # HPA for gateway/guardrail
    }
  }

  # Maintenance window — Sundays 02:00–06:00 UTC (low traffic)
  maintenance_policy {
    recurring_window {
      start_time = "2024-01-07T02:00:00Z"
      end_time   = "2024-01-07T06:00:00Z"
      recurrence = "FREQ=WEEKLY;BYDAY=SU"
    }
  }

  # Logging & monitoring — Cloud Operations (free tier)
  logging_config {
    enable_components = ["SYSTEM_COMPONENTS", "WORKLOADS"]
  }

  monitoring_config {
    enable_components = ["SYSTEM_COMPONENTS"]
    managed_prometheus { enabled = true }
  }

  deletion_protection = var.environment == "prod"
}

# ── Kubernetes Service Account bound to GCP SA (Workload Identity) ──────────
resource "google_service_account" "bankrag_ksa" {
  account_id   = "${var.prefix}-gke-sa"
  display_name = "BankRAG GKE Workload SA"
  project      = var.project_id
}

resource "google_project_iam_member" "ksa_secret_accessor" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.bankrag_ksa.email}"
}

resource "google_project_iam_member" "ksa_ar_reader" {
  project = var.project_id
  role    = "roles/artifactregistry.reader"
  member  = "serviceAccount:${google_service_account.bankrag_ksa.email}"
}

resource "google_project_iam_member" "ksa_gcs_access" {
  project = var.project_id
  role    = "roles/storage.objectViewer"
  member  = "serviceAccount:${google_service_account.bankrag_ksa.email}"
}

# Bind GCP SA → K8s SA (Workload Identity)
resource "google_service_account_iam_member" "workload_identity_binding" {
  service_account_id = google_service_account.bankrag_ksa.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "serviceAccount:${var.project_id}.svc.id.goog[bankrag-${var.environment}/bankrag-sa]"
}

# ── PROD GPU node pool (Standard cluster — uncomment when needed) ─────────────
# For running Ollama locally on GPU within the cluster:
#
# resource "google_container_node_pool" "gpu_pool" {
#   name    = "gpu-pool"
#   cluster = google_container_cluster.bankrag.name
#   ...
#   node_config {
#     machine_type = "n1-standard-4"
#     guest_accelerator {
#       type  = "nvidia-tesla-t4"
#       count = 1
#     }
#   }
#   autoscaling { min_node_count = 1; max_node_count = 3 }
# }
