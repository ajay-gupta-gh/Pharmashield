# Auth reads DATABRICKS_HOST and DATABRICKS_TOKEN from environment variables
# (never hardcode your token in .tf files or commit terraform.tfvars).
provider "databricks" {
  host = var.databricks_host
}

# Scoped strictly to the new demo SQL Warehouse.
# Does NOT touch existing pharmashield catalog, Delta tables, notebooks, or jobs.
resource "databricks_sql_endpoint" "pharmashield_demo" {
  name                      = var.warehouse_name
  cluster_size              = var.cluster_size
  min_num_clusters          = 1
  max_num_clusters          = 1
  auto_stop_mins            = var.auto_stop_mins
  enable_photon             = true
  enable_serverless_compute = var.enable_serverless_compute
  warehouse_type            = var.warehouse_type

  tags {
    custom_tags {
      key   = "project"
      value = "PharmaShield-AI"
    }
    custom_tags {
      key   = "purpose"
      value = "local-demo"
    }
  }
}
