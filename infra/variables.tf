variable "project_name" {
  description = "Prefixo usado para nomear os recursos na AWS."
  type        = string
  default     = "anagabriela"
}

variable "aws_region" {
  description = "Região AWS. Padrão: São Paulo (sa-east-1) para manter dados no Brasil."
  type        = string
  default     = "sa-east-1"
}

variable "availability_zone" {
  description = "Zona de disponibilidade da instância Lightsail."
  type        = string
  default     = "sa-east-1a"
}

variable "domain" {
  description = "Domínio principal do app (ex.: clientes.anagabriela.com.br)."
  type        = string
}

variable "ses_domain" {
  description = "Domínio usado para envio de e-mails no Amazon SES (ex.: anagabriela.com.br). Se vazio, usa var.domain."
  type        = string
  default     = ""
}

variable "instance_bundle_id" {
  description = "Plano da instância Lightsail (micro_3_0 = 1 GB RAM / US$ 7; small_3_0 = 2 GB RAM / US$ 12)."
  type        = string
  default     = "micro_3_0"
}

variable "instance_blueprint_id" {
  description = "Sistema operacional da instância Lightsail."
  type        = string
  default     = "ubuntu_24_04"
}

variable "bucket_name" {
  description = "Nome único global do bucket Lightsail (3-54 chars, letras minúsculas, números e hífen)."
  type        = string
}

variable "bucket_bundle_id" {
  description = "Plano do bucket Lightsail (small_1_0 = 5 GB / US$ 1)."
  type        = string
  default     = "small_1_0"
}

variable "ssh_public_key_path" {
  description = "Caminho local da chave pública SSH para acessar o servidor."
  type        = string
  default     = "~/.ssh/id_ed25519.pub"
}

variable "ssh_allowed_cidrs" {
  description = "Lista de CIDRs IPv4 autorizados na porta 22 (ex.: [\"203.0.113.10/32\"])."
  type        = list(string)

  validation {
    condition     = length(var.ssh_allowed_cidrs) > 0
    error_message = "Informe pelo menos um CIDR em ssh_allowed_cidrs para restringir o acesso SSH."
  }
}

variable "snapshot_time_utc" {
  description = "Horário diário do snapshot automático do Lightsail em UTC (06:30 UTC = 03:30 Brasília)."
  type        = string
  default     = "06:30"
}
