#!/bin/sh
# Bootstrap HTTPS in the disposable CI container using the runner's public CAs.
set -eu
if [ ! -f /run/ci-host-ca.crt ] || [ ! -s /run/ci-host-ca.crt ]; then
    echo 'Missing read-only CI runner CA bundle; refusing unverified HTTPS.' >&2
    exit 2
fi
sed -i \
    -e 's|http://archive.ubuntu.com/ubuntu|https://archive.ubuntu.com/ubuntu|g' \
    -e 's|http://security.ubuntu.com/ubuntu|https://security.ubuntu.com/ubuntu|g' \
    /etc/apt/sources.list.d/ubuntu.sources
printf '%s\n' \
    'Acquire::https::CaInfo "/run/ci-host-ca.crt";' \
    'Acquire::Retries "3";' \
    'APT::Update::Error-Mode "any";' \
    > /etc/apt/apt.conf.d/80sil-ci-network
apt-get update
