data "aws_caller_identity" "me" {}

data "aws_ami" "ubuntu" {
  owners      = ["099720109477"] # Canonical
  most_recent = true
  filter {
    name   = "name"
    values = ["ubuntu/images/hvm-ssd-gp3/ubuntu-noble-24.04-amd64-server-*"]
  }
}

resource "aws_iam_role" "server" {
  name = "${var.name}-server"
  assume_role_policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Principal = { Service = "ec2.amazonaws.com" }, Action = "sts:AssumeRole" }]
  })
}

resource "aws_iam_role_policy_attachment" "session_manager" {
  role       = aws_iam_role.server.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "server" {
  name = "server"
  role = aws_iam_role.server.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = "ecr:GetAuthorizationToken", Resource = "*" },
    { Effect = "Allow", Action = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"], Resource = aws_ecr_repository.app.arn },
    { Effect = "Allow", Action = "s3:GetObject", Resource = "${aws_s3_bucket.files.arn}/releases/*" },
    { Effect = "Allow", Action = "s3:PutObject", Resource = ["${aws_s3_bucket.files.arn}/backups/*", "${aws_s3_bucket.files.arn}/logs/*"] },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.files.arn },
    { Effect = "Allow", Action = "ssm:PutParameter", Resource = "arn:aws:ssm:${var.region}:${data.aws_caller_identity.me.account_id}:parameter/${var.name}/setup-code" },
  ] })
}

resource "aws_iam_instance_profile" "server" {
  name = "${var.name}-server"
  role = aws_iam_role.server.name
}

resource "aws_instance" "server" {
  ami                    = data.aws_ami.ubuntu.id
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.web.id]
  iam_instance_profile   = aws_iam_instance_profile.server.name
  tags                   = { Name = var.name }

  user_data = join("\n", [
    "#!/bin/bash",
    "export FIXED_IP='${aws_eip.web.public_ip}' VOLUME='${aws_ebs_volume.data.id}' BUCKET='${aws_s3_bucket.files.id}' AWS_DEFAULT_REGION='${var.region}'",
    file("${path.module}/server-setup.sh"),
  ])

  # The hop limit keeps the containers away from the server's AWS permissions
  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  root_block_device {
    volume_size = 20
    volume_type = "gp3"
    encrypted   = true
  }

  lifecycle {
    ignore_changes = [ami, user_data] # new Ubuntu images must not replace a running server
  }

  depends_on = [aws_iam_role_policy.server, aws_iam_role_policy_attachment.session_manager, aws_route_table_association.public]
}
