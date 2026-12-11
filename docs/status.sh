#!/bin/bash

echo "=========================="
echo "SERVER"
echo "=========================="

hostname

echo
echo "OS"

lsb_release -d

echo
echo "IP"

hostname -I

echo
echo "MEMORY"

free -h

echo
echo "DISK"

df -h

echo
echo "NODE"

node -v

echo
echo "NPM"

npm -v

echo
echo "PYTHON"

python3 --version

echo
echo "MYSQL"

systemctl is-active mysql

