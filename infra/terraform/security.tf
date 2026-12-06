# Only HTTP and HTTPS in; no SSH (access is through SSM Session Manager). Spec 006 AC-4.

resource "aws_security_group" "app" {
  name        = "${local.name}-app"
  description = "Web traffic to ${local.name}"
  vpc_id      = aws_vpc.main.id
  tags        = { Name = "${local.name}-app" }
}

locals {
  ingress = {
    for pair in setproduct(var.ingress_cidrs, [
      { port = 80, protocol = "tcp" },  # redirects to https; ACME HTTP challenge
      { port = 443, protocol = "tcp" }, # https
      { port = 443, protocol = "udp" }, # http/3
    ]) : "${pair[0]}-${pair[1].protocol}-${pair[1].port}" => { cidr = pair[0], port = pair[1].port, protocol = pair[1].protocol }
  }
}

resource "aws_vpc_security_group_ingress_rule" "web" {
  for_each          = local.ingress
  security_group_id = aws_security_group.app.id
  cidr_ipv4         = each.value.cidr
  ip_protocol       = each.value.protocol
  from_port         = each.value.port
  to_port           = each.value.port
  description       = "${upper(each.value.protocol)} ${each.value.port}"
}

resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.app.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
  description       = "Image pulls, AWS APIs, Let's Encrypt, model and LLM APIs"
}
