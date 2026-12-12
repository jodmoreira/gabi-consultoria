#!/usr/bin/env bash
# Prepara um servidor Lightsail novo (Ubuntu 24.04). Rodar uma vez, a partir do Mac:
#   ssh ubuntu@IP 'sudo bash -s' < deploy/lightsail/preparar-servidor.sh
set -euo pipefail

# Memória extra em disco: cobre picos (ex.: PDF grande) num servidor de 1 GB.
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
echo 'vm.swappiness=10' > /etc/sysctl.d/90-anagabriela.conf
sysctl -p /etc/sysctl.d/90-anagabriela.conf

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y docker.io docker-compose-v2 unattended-upgrades rsync
# Atualizações de segurança automáticas do sistema.
dpkg-reconfigure -f noninteractive unattended-upgrades
systemctl enable --now docker
usermod -aG docker ubuntu

install -d -o ubuntu -g ubuntu /opt/anagabriela
install -d -o ubuntu -g ubuntu /var/log/anagabriela
cat > /etc/logrotate.d/anagabriela <<'EOF'
/var/log/anagabriela/*.log {
  monthly
  rotate 6
  compress
  missingok
  notifempty
}
EOF

echo "Servidor pronto. Saia e entre de novo no SSH para o grupo docker valer."
