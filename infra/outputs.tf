output "server_public_ip" {
  description = "IP fixo do servidor Lightsail (aponte o registro A do DNS para este IP)."
  value       = aws_lightsail_static_ip.app.ip_address
}

output "ssh_command" {
  description = "Comando para acessar o servidor via SSH."
  value       = "ssh ubuntu@${aws_lightsail_static_ip.app.ip_address}"
}

output "s3_bucket" {
  description = "Nome do bucket Lightsail (S3_BUCKET no .env)."
  value       = aws_lightsail_bucket.storage.name
}

output "s3_access_key_id" {
  description = "Chave de acesso do bucket (S3_ACCESS_KEY_ID no .env)."
  value       = aws_lightsail_bucket_access_key.app.id
  sensitive   = true
}

output "s3_secret_access_key" {
  description = "Segredo do bucket (S3_SECRET_ACCESS_KEY no .env)."
  value       = aws_lightsail_bucket_access_key.app.secret_access_key
  sensitive   = true
}

output "smtp_host" {
  description = "Host SMTP do Amazon SES (SMTP_HOST no .env)."
  value       = "email-smtp.${var.aws_region}.amazonaws.com"
}

output "smtp_user" {
  description = "Usuário SMTP do Amazon SES (SMTP_USER no .env)."
  value       = aws_iam_access_key.ses_smtp.id
  sensitive   = true
}

output "smtp_password" {
  description = "Senha SMTP do Amazon SES (SMTP_PASSWORD no .env)."
  value       = aws_iam_access_key.ses_smtp.ses_smtp_password_v4
  sensitive   = true
}

output "dns_records_to_create" {
  description = "Registros DNS a criar no seu provedor (ex.: Cloudflare em modo DNS only)."
  value = {
    app_a_record = {
      type  = "A"
      name  = var.domain
      value = aws_lightsail_static_ip.app.ip_address
    }
    ses_verification_txt = {
      type  = "TXT"
      name  = "_amazonses.${local.ses_domain}"
      value = aws_ses_domain_identity.mail.verification_token
    }
    ses_dkim_cnames = [
      for token in aws_ses_domain_dkim.mail.dkim_tokens : {
        type  = "CNAME"
        name  = "${token}._domainkey.${local.ses_domain}"
        value = "${token}.dkim.amazonses.com"
      }
    ]
    spf_txt = {
      type  = "TXT"
      name  = local.ses_domain
      value = "v=spf1 include:amazonses.com ~all"
    }
    dmarc_txt = {
      type  = "TXT"
      name  = "_dmarc.${local.ses_domain}"
      value = "v=DMARC1; p=quarantine"
    }
  }
}
