output "address" {
  value = var.domain != "" ? var.domain : "${aws_eip.web.public_ip}.sslip.io"
}

output "server_ip" {
  value = aws_eip.web.public_ip
}

output "server_id" {
  value = aws_instance.server.id
}

output "image" {
  value = aws_ecr_repository.app.repository_url
}

output "bucket" {
  value = aws_s3_bucket.files.id
}
