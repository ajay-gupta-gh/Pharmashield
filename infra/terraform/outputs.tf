output "warehouse_id" {
  description = "Created SQL Warehouse ID"
  value       = databricks_sql_endpoint.pharmashield_demo.id
}

output "databricks_server_hostname" {
  description = "Value for DATABRICKS_SERVER_HOSTNAME in root .env"
  value       = replace(var.databricks_host, "https://", "")
}

output "databricks_http_path" {
  description = "Value for DATABRICKS_HTTP_PATH in root .env"
  value       = databricks_sql_endpoint.pharmashield_demo.odbc_params[0].path
}
