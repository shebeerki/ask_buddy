# The public hosted zone already exists (domain registered at Hostinger, name servers pointed
# to Route53). Terraform only reads it and adds the app's record (ADR 0008).

data "aws_route53_zone" "main" {
  name         = var.domain_name
  private_zone = false
}

resource "aws_route53_record" "app" {
  zone_id = data.aws_route53_zone.main.zone_id
  name    = local.host
  type    = "A"
  ttl     = var.dns_ttl
  records = [aws_eip.app.public_ip]
}
