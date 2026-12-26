variable "databricks_host" {
  description = "Azure Databricks workspace URL (WorkspaceAjay)"
  type        = string
  default     = "https://adb-7405608494492851.11.azuredatabricks.net"
}

variable "warehouse_name" {
  description = "Name of the demo SQL Warehouse"
  type        = string
  default     = "pharmashield-demo-wh"
}

variable "cluster_size" {
  description = "Smallest cost-safe size for the PharmaShield AI demo"
  type        = string
  default     = "2X-Small"
}

variable "auto_stop_mins" {
  description = "Minutes of inactivity before the warehouse auto-stops"
  type        = number
  default     = 10
}

variable "enable_serverless_compute" {
  description = "Set false if Serverless SQL is not enabled in your workspace/region"
  type        = bool
  default     = true
}

variable "warehouse_type" {
  description = "PRO (recommended) or CLASSIC"
  type        = string
  default     = "PRO"
}
