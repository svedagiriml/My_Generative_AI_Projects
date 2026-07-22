# terraform/modules/vpc/main.tf
# ── VPC + Subnets for BankRAG GKE cluster ─────────────────────────────────

resource "google_compute_network" "bankrag_vpc" {
  name                    = "${var.prefix}-vpc"
  project                 = var.project_id
  auto_create_subnetworks = false
  description             = "BankRAG dedicated VPC"
}

resource "google_compute_subnetwork" "gke_subnet" {
  name          = "${var.prefix}-gke-subnet"
  project       = var.project_id
  region        = var.region
  network       = google_compute_network.bankrag_vpc.id
  ip_cidr_range = var.subnet_cidr             # e.g. "10.0.0.0/20"

  # Secondary ranges for GKE Pods and Services
  secondary_ip_range {
    range_name    = "pods"
    ip_cidr_range = var.pods_cidr             # e.g. "10.16.0.0/14"
  }

  secondary_ip_range {
    range_name    = "services"
    ip_cidr_range = var.services_cidr         # e.g. "10.20.0.0/20"
  }

  private_ip_google_access = true             # allow GCS/AR without NAT
}

# Cloud NAT — lets private GKE nodes reach internet (for HuggingFace model pull)
resource "google_compute_router" "nat_router" {
  name    = "${var.prefix}-nat-router"
  project = var.project_id
  region  = var.region
  network = google_compute_network.bankrag_vpc.id
}

resource "google_compute_router_nat" "nat" {
  name                               = "${var.prefix}-nat"
  project                            = var.project_id
  router                             = google_compute_router.nat_router.name
  region                             = var.region
  nat_ip_allocate_option             = "AUTO_ONLY"
  source_subnetwork_ip_ranges_to_nat = "ALL_SUBNETWORKS_ALL_IP_RANGES"
}

# Firewall — allow internal GKE pod-to-pod and health-check traffic
resource "google_compute_firewall" "allow_internal" {
  name    = "${var.prefix}-allow-internal"
  project = var.project_id
  network = google_compute_network.bankrag_vpc.name

  allow {
    protocol = "tcp"
    ports    = ["8000-8004", "443", "80"]
  }

  source_ranges = [var.subnet_cidr, var.pods_cidr]
  description   = "Allow traffic between BankRAG microservices"
}

resource "google_compute_firewall" "allow_health_checks" {
  name    = "${var.prefix}-allow-health-checks"
  project = var.project_id
  network = google_compute_network.bankrag_vpc.name

  allow {
    protocol = "tcp"
  }

  # GCP health-check probe IP ranges
  source_ranges = ["35.191.0.0/16", "130.211.0.0/22"]
  description   = "Allow GCP load-balancer health checks"
}
