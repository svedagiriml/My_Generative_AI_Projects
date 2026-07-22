output "network_id"          { value = google_compute_network.bankrag_vpc.id }
output "network_name"        { value = google_compute_network.bankrag_vpc.name }
output "subnet_id"           { value = google_compute_subnetwork.gke_subnet.id }
output "subnet_name"         { value = google_compute_subnetwork.gke_subnet.name }
output "pods_range_name"     { value = "pods" }
output "services_range_name" { value = "services" }
