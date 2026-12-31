#!/usr/bin/env bash
# Creates a free Azure SQL Database and runs the whole pipeline on it, from Azure Cloud Shell.
#   bash infra/azure/cloudshell.sh plan     show what would be created, change nothing
#   bash infra/azure/cloudshell.sh run      create what is missing, then run the pipeline
#   bash infra/azure/cloudshell.sh remove   delete the whole resource group (asks first)
#
# No passwords: Microsoft Entra sign-in only. Free tier with AutoPause, so it stops at the monthly
# limit and cannot bill overage. The firewall is opened for this session only, then closed again.
set -euo pipefail
cd "$(dirname "$0")/../.."

RG="${RG:-rg-perfreview}"
DB="${DB:-perfreview}"
LOCATION="${LOCATION:-canadaeast}"   # Canada Central was refusing new servers in December 2026
SUBSCRIPTION=$(az account show --query id -o tsv)
# Server names are shared by all of Azure and tied to one region, even after a failed attempt,
# so add a short code that is stable for this subscription and region.
SERVER="${SERVER:-sql-perfreview-$(printf %s "$SUBSCRIPTION/$LOCATION" | sha256sum | cut -c1-8)}"
RULE="cloudshell-session"

echo "Subscription: $(az account show --query name -o tsv)"
echo "Signed in as: $(az ad signed-in-user show --query userPrincipalName -o tsv)"
echo "Will use:     $SERVER / $DB in $LOCATION (resource group $RG)"
echo "Cost:         free tier, stops at the monthly limit"

case "${1:-plan}" in
  plan) echo "Nothing was changed. Use 'run' to go ahead."; exit 0 ;;
  remove) az group delete --name "$RG"; exit 0 ;;
  run) ;;
  *) echo "Use plan, run or remove"; exit 2 ;;
esac

close_firewall() {
  az sql server firewall-rule delete -g "$RG" -s "$SERVER" -n "$RULE" -o none 2>/dev/null || true
  echo "Firewall closed again."
}

echo "== Creating what is missing"
az provider register --namespace Microsoft.Sql --wait
# An existing group keeps its own location; the server can be in another region.
if [ "$(az group exists -n "$RG")" != "true" ]; then az group create -n "$RG" -l "$LOCATION" -o none; fi
if ! az sql server show -g "$RG" -n "$SERVER" -o none 2>/dev/null; then
  az sql server create -g "$RG" -n "$SERVER" -l "$LOCATION" --minimal-tls-version 1.2 \
    --enable-ad-only-auth --external-admin-principal-type User \
    --external-admin-name "$(az ad signed-in-user show --query userPrincipalName -o tsv)" \
    --external-admin-sid "$(az ad signed-in-user show --query id -o tsv)" -o none
fi
if ! az sql db show -g "$RG" -s "$SERVER" -n "$DB" -o none 2>/dev/null; then
  az sql db create -g "$RG" -s "$SERVER" -n "$DB" --edition GeneralPurpose --family Gen5 --capacity 2 \
    --compute-model Serverless --use-free-limit true --free-limit-exhaustion-behavior AutoPause -o none
fi
FREE=$(az sql db show -g "$RG" -s "$SERVER" -n "$DB" --query "[useFreeLimit, freeLimitExhaustionBehavior]" -o tsv | tr '\n' ' ')
if [ "$FREE" != "true AutoPause " ] && [ "$FREE" != "True AutoPause " ]; then
  echo "STOP: the database is not on the free limit with AutoPause (got: $FREE)."; exit 1
fi

trap close_firewall EXIT
IP=$(curl -fsS https://api.ipify.org)
az sql server firewall-rule create -g "$RG" -s "$SERVER" -n "$RULE" \
  --start-ip-address "$IP" --end-ip-address "$IP" -o none

echo "== Installing the Python packages"
python3 -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check -r requirements-azure.txt

echo "== Running the pipeline on Azure SQL Database"
export PYTHONPATH=src AZURE_SQL_SERVER="$SERVER.database.windows.net" AZURE_SQL_DATABASE="$DB"
.venv/bin/python -m perfreview run
.venv/bin/python -m perfreview verify
