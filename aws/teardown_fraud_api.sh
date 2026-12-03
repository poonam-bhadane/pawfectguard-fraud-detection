#!/bin/zsh
# =============================================================================
# Delete every resource created by provision_fraud_api.sh and deploy_site.sh.
# Only touches resources named pfg-* / pet-food-fraud-*. The CDP project is not touched.
#
#   export AWS_PAGER=""
#   zsh aws/teardown_fraud_api.sh          # API, Lambdas, table, roles, SNS, budget
#   zsh aws/teardown_fraud_api.sh --site   # also the website bucket and CloudFront
# =============================================================================
set -u
PROFILE=${AWS_PROFILE:?"Set AWS_PROFILE first, e.g. export AWS_PROFILE=my-sso-profile"}
REGION=us-east-1
ACCOUNT=$(aws sts get-caller-identity --profile $PROFILE --query Account --output text 2>/dev/null) || { echo "NOT AUTHENTICATED: aws sso login --profile $PROFILE"; exit 1; }
A="--profile $PROFILE --region $REGION"
say() { echo "\n=== $1 ===" }

say "API Gateway"
API_ID=$(aws apigatewayv2 get-apis $=A --query "Items[?Name=='pfg-check-api'].ApiId | [0]" --output text)
[[ "$API_ID" != "None" && -n "$API_ID" ]] && aws apigatewayv2 delete-api --api-id $API_ID $=A && echo "deleted $API_ID"

say "Lambdas and log groups"
for FN in pfg-check pfg-cost-guard; do
  aws lambda delete-function --function-name $FN $=A 2>/dev/null && echo "deleted $FN"
  aws logs delete-log-group --log-group-name /aws/lambda/$FN $=A 2>/dev/null
done

say "DynamoDB"
aws dynamodb delete-table --table-name pfg-demo-state $=A >/dev/null 2>&1 && echo "table delete requested"

say "SNS and budget"
aws sns delete-topic --topic-arn arn:aws:sns:$REGION:$ACCOUNT:pfg-budget-alarm $=A 2>/dev/null && echo "topic deleted"
aws budgets delete-budget --account-id $ACCOUNT --budget-name pfg-monthly --profile $PROFILE 2>/dev/null && echo "budget deleted"

say "IAM roles"
for R in pfg-check-role pfg-guard-role; do
  aws iam detach-role-policy --role-name $R --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole --profile $PROFILE 2>/dev/null
  for P in $(aws iam list-role-policies --role-name $R --profile $PROFILE --query 'PolicyNames[]' --output text 2>/dev/null); do
    aws iam delete-role-policy --role-name $R --policy-name $P --profile $PROFILE
  done
  aws iam delete-role --role-name $R --profile $PROFILE 2>/dev/null && echo "deleted $R"
done

if [[ "${1:-}" == "--site" ]]; then
  say "Website (CloudFront + bucket)"
  SITE_BUCKET=pfg-site-$ACCOUNT
  DIST_ID=$(aws cloudfront list-distributions --profile $PROFILE --query "DistributionList.Items[?Comment=='PawfectGuard site'].Id | [0]" --output text)
  if [[ "$DIST_ID" != "None" && -n "$DIST_ID" ]]; then
    ETAG=$(aws cloudfront get-distribution-config --id $DIST_ID --profile $PROFILE --query 'ETag' --output text)
    aws cloudfront get-distribution-config --id $DIST_ID --profile $PROFILE --query 'DistributionConfig' > /tmp/pfg-dist.json
    python3 - <<'PY'
import json
p = "/tmp/pfg-dist.json"
d = json.load(open(p)); d["Enabled"] = False; json.dump(d, open(p, "w"))
PY
    aws cloudfront update-distribution --id $DIST_ID --if-match "$ETAG" --distribution-config file:///tmp/pfg-dist.json --profile $PROFILE >/dev/null
    echo "distribution disabled. Wait ~10 minutes, then run:"
    echo "  aws cloudfront delete-distribution --id $DIST_ID --if-match \$(aws cloudfront get-distribution --id $DIST_ID --profile $PROFILE --query ETag --output text) --profile $PROFILE"
  fi
  aws s3 rm s3://$SITE_BUCKET --recursive $=A 2>/dev/null
  aws s3api delete-bucket --bucket $SITE_BUCKET $=A 2>/dev/null && echo "bucket deleted"
fi
echo "\nDone."
