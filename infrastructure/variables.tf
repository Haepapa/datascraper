variable "location" {
  default = "AustraliaEast"
}
variable "project_name" {
  default = "datascraper"
}

variable "function_auth_client_id" {
  description = "Client ID of the single-tenant Microsoft Entra app registration used by Function App Authentication."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", var.function_auth_client_id))
    error_message = "function_auth_client_id must be an Entra application client ID in UUID format."
  }
}

variable "function_auth_allowed_identity" {
  description = "Entra object ID of the only user allowed to sign in to the Function App."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$", var.function_auth_allowed_identity))
    error_message = "function_auth_allowed_identity must be the user's Entra object ID in UUID format."
  }
}