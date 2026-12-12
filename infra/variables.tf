variable "name" {
  type    = string
  default = "attestra"
}

variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "domain" {
  type        = string
  default     = ""
  description = "Your domain name. Empty gives a free address made from the server's IP."
  validation {
    condition     = can(regex("^[A-Za-z0-9.-]*$", var.domain))
    error_message = "Give the domain only, such as attestra.example.com."
  }
}

variable "alert_email" {
  type        = string
  default     = ""
  description = "Gets server alarms and the cost alert. Empty means none."
}

variable "monthly_budget_usd" {
  type    = number
  default = 60
}

variable "instance_type" {
  type    = string
  default = "t3.medium"
}

variable "data_gb" {
  type    = number
  default = 50
}
