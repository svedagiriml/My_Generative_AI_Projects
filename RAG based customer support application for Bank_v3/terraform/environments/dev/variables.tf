variable "project_id"        { type = string }
variable "region"            { type = string; default = "asia-south1" }
variable "langsmith_api_key" { type = string; sensitive = true; default = "" }
variable "ollama_url"        { type = string; default = "http://ollama-svc:11434" }
