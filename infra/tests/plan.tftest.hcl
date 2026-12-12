# Runs without an AWS account: `terraform test`
mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-south-1a"] }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:ap-south-1:111122223333:attestra-alerts" }
  }
}

run "defaults" {
  command = apply
  assert {
    condition     = endswith(output.address, ".sslip.io")
    error_message = "Without a domain, the free address is used."
  }
  assert {
    condition     = aws_ebs_volume.data.encrypted && aws_ebs_volume.data.final_snapshot
    error_message = "The data disk must be encrypted and keep a last snapshot."
  }
  assert {
    condition     = toset([for r in aws_vpc_security_group_ingress_rule.web : r.from_port]) == toset([80, 443])
    error_message = "Only the web ports may be open."
  }
  assert {
    condition     = aws_instance.server.metadata_options[0].http_tokens == "required"
    error_message = "The old metadata service must stay off."
  }
  assert {
    condition     = length(aws_budgets_budget.monthly) == 0
    error_message = "No email, no alerts."
  }
}

run "own_domain_and_alerts" {
  command = apply
  variables {
    domain      = "attestra.example.com"
    alert_email = "alerts@example.com"
  }
  assert {
    condition     = output.address == "attestra.example.com" && length(aws_budgets_budget.monthly) == 1
    error_message = "The domain and the alerts must be used."
  }
}

run "refuses_a_web_address_as_domain" {
  command = plan
  variables {
    domain = "https://attestra.example.com/"
  }
  expect_failures = [var.domain]
}
