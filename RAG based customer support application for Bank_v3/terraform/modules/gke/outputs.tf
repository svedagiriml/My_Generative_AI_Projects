output "cluster_name"     { value = google_container_cluster.bankrag.name }
output "cluster_endpoint" { value = google_container_cluster.bankrag.endpoint }
output "ksa_email"        { value = google_service_account.bankrag_ksa.email }
