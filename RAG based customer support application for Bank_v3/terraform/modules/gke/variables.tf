variable "project_id"          { type = string }
variable "region"              { type = string }
variable "prefix"              { type = string; default = "bankrag" }
variable "environment"         { type = string }
variable "network_name"        { type = string }
variable "subnet_name"         { type = string }
variable "pods_range_name"     { type = string }
variable "services_range_name" { type = string }
variable "master_cidr"         { type = string; default = "172.16.0.0/28" }
