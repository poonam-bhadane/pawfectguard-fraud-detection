#!/bin/zsh
# =============================================================================
# PawfectGuard live API (optional part of the site).
#   POST /check -> API Gateway (HTTP API, throttled) -> Lambda -> DynamoDB (read-only snapshot)
#
# Cost controls created here:
#   1. API throttle: 2 requests/second, burst 5            (hard cap on traffic)
#   2. Lambda reserved concurrency 5 (if the account allows it)
#   3. Budget alarm -> SNS -> cost-guard Lambda switches the API OFF automatically
#   4. Log retention 7 days, DynamoDB on-demand, no servers
# Manual off switch afterwards:  zsh aws/kill_switch.sh off
# Delete everything:             zsh aws/teardown_fraud_api.sh
#
# Run from the pet-food-fraud-detection folder:
#   export AWS_PAGER=""
#   aws sso login --profile $AWS_PROFILE
#   ALERT_EMAIL=you@example.com BUDGET_USD=5 zsh aws/provision_fraud_api.sh
# Safe to re-run: existing resources are updated, not duplicated.
# =============================================================================
set -u
PROFILE=${AWS_PROFILE:?"Set AWS_PROFILE first, e.g. export AWS_PROFILE=my-sso-profile"}
REGION=us-east-1
ACCOUNT=$(aws sts get-caller-identity --profile $PROFILE --query Account --output text 2>/dev/null) || { echo "NOT AUTHENTICATED: aws sso login --profile $PROFILE"; exit 1; }
TABLE=pfg-demo-state
FN=pfg-check
GUARD_FN=pfg-cost-guard
ROLE=pfg-check-role
GUARD_ROLE=pfg-guard-role
API_NAME=pfg-check-api
TOPIC=pfg-budget-alarm
BUDGET=pfg-monthly
BUDGET_USD=${BUDGET_USD:-10}
ALERT_EMAIL=${ALERT_EMAIL:-}
HERE=${0:A:h}                    # .../pet-food-fraud-detection/aws
ROOT=${HERE:h}
OUT="$HERE/out"; mkdir -p "$OUT"
A="--profile $PROFILE --region $REGION"
say() { echo "\n=== $1 ===" }

[[ -z "$ALERT_EMAIL" ]] && { echo "Set ALERT_EMAIL=you@example.com (budget alerts go there)."; exit 1; }

say "0. Verify identity"
aws sts get-caller-identity $=A --output text || { echo "NOT AUTHENTICATED: aws sso login --profile $PROFILE"; exit 1; }

# -----------------------------------------------------------------------------
say "1. DynamoDB table (on-demand, read-only snapshot)"
aws dynamodb create-table --table-name $TABLE --billing-mode PAY_PER_REQUEST \
  --attribute-definitions AttributeName=pk,AttributeType=S \
  --key-schema AttributeName=pk,KeyType=HASH \
  --tags Key=project,Value=pet-food-fraud $=A >/dev/null 2>"$OUT/01-table-err.txt" \
  && echo "table created" || echo "(table may already exist)"
aws dynamodb wait table-exists --table-name $TABLE $=A
TABLE_ARN=$(aws dynamodb describe-table --table-name $TABLE $=A --query 'Table.TableArn' --output text)
echo "TABLE_ARN=$TABLE_ARN"

say "2. Load the demo snapshot"
python3 "$HERE/load_demo_state.py" $PROFILE $REGION $TABLE

# -----------------------------------------------------------------------------
say "3. IAM role for the check Lambda (read this table only)"
aws iam create-role --role-name $ROLE --assume-role-policy-document file://"$HERE/iam/lambda-trust.json" \
  --tags Key=project,Value=pet-food-fraud --profile $PROFILE >/dev/null 2>&1 && echo "role created" || echo "(role may exist)"
aws iam attach-role-policy --role-name $ROLE --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole --profile $PROFILE
cat > "$OUT/check-inline.json" <<JSON
{ "Version":"2012-10-17","Statement":[
  {"Effect":"Allow","Action":["dynamodb:BatchGetItem","dynamodb:GetItem"],"Resource":"$TABLE_ARN"}
]}
JSON
aws iam put-role-policy --role-name $ROLE --policy-name read-demo-table --policy-document file://"$OUT/check-inline.json" --profile $PROFILE
ROLE_ARN=$(aws iam get-role --role-name $ROLE --profile $PROFILE --query 'Role.Arn' --output text)
echo "waiting 10s for IAM propagation..."; sleep 10

# -----------------------------------------------------------------------------
say "4. Package and create the check Lambda"
BUILD="$OUT/build-check"; rm -rf "$BUILD"; mkdir -p "$BUILD"
cp "$HERE/lambda/handler.py" "$ROOT/src/normalize.py" "$ROOT/src/scoring.py" "$BUILD/"
( cd "$BUILD" && zip -q -r "$OUT/check.zip" . )
aws lambda create-function --function-name $FN --runtime python3.12 --role "$ROLE_ARN" \
  --handler handler.handler --zip-file fileb://"$OUT/check.zip" \
  --environment "Variables={TABLE_NAME=$TABLE}" --timeout 5 --memory-size 128 \
  --tags project=pet-food-fraud $=A >/dev/null 2>"$OUT/04-lambda-err.txt" \
  && echo "lambda created" || { echo "(exists, updating code)"; \
     aws lambda update-function-code --function-name $FN --zip-file fileb://"$OUT/check.zip" $=A >/dev/null; }
aws lambda wait function-updated --function-name $FN $=A
FN_ARN=$(aws lambda get-function --function-name $FN $=A --query 'Configuration.FunctionArn' --output text)
aws logs create-log-group --log-group-name /aws/lambda/$FN $=A 2>/dev/null
aws logs put-retention-policy --log-group-name /aws/lambda/$FN --retention-in-days 7 $=A
aws lambda put-function-concurrency --function-name $FN --reserved-concurrent-executions 5 $=A >/dev/null 2>"$OUT/04-concurrency-err.txt" \
  && echo "reserved concurrency = 5" || echo "(account concurrency limit too low to reserve 5, relying on API throttle)"

# -----------------------------------------------------------------------------
say "5. HTTP API with throttling"
API_ID=$(aws apigatewayv2 get-apis $=A --query "Items[?Name=='$API_NAME'].ApiId | [0]" --output text)
if [[ "$API_ID" == "None" || -z "$API_ID" ]]; then
  API_ID=$(aws apigatewayv2 create-api --name $API_NAME --protocol-type HTTP \
    --cors-configuration AllowOrigins="*",AllowMethods="POST,OPTIONS",AllowHeaders="content-type",MaxAge=3600 \
    --tags project=pet-food-fraud $=A --query 'ApiId' --output text)
  INTEG_ID=$(aws apigatewayv2 create-integration --api-id $API_ID --integration-type AWS_PROXY \
    --integration-uri "$FN_ARN" --payload-format-version 2.0 $=A --query 'IntegrationId' --output text)
  aws apigatewayv2 create-route --api-id $API_ID --route-key 'POST /check' --target "integrations/$INTEG_ID" $=A >/dev/null
  aws apigatewayv2 create-stage --api-id $API_ID --stage-name '$default' --auto-deploy \
    --default-route-settings ThrottlingBurstLimit=5,ThrottlingRateLimit=2 $=A >/dev/null
  aws lambda add-permission --function-name $FN --statement-id apigw-invoke --action lambda:InvokeFunction \
    --principal apigateway.amazonaws.com --source-arn "arn:aws:execute-api:$REGION:$ACCOUNT:$API_ID/*/*/check" $=A >/dev/null
else
  echo "(API exists: $API_ID)"
fi
ENDPOINT="https://$API_ID.execute-api.$REGION.amazonaws.com/check"
echo "$ENDPOINT" > "$OUT/endpoint.txt"; echo "ENDPOINT=$ENDPOINT"

# -----------------------------------------------------------------------------
say "6. Cost guard: budget -> SNS -> Lambda that switches the API off"
aws iam create-role --role-name $GUARD_ROLE --assume-role-policy-document file://"$HERE/iam/lambda-trust.json" \
  --tags Key=project,Value=pet-food-fraud --profile $PROFILE >/dev/null 2>&1 && echo "guard role created" || echo "(guard role may exist)"
aws iam attach-role-policy --role-name $GUARD_ROLE --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole --profile $PROFILE
cat > "$OUT/guard-inline.json" <<JSON
{ "Version":"2012-10-17","Statement":[
  {"Effect":"Allow","Action":"lambda:PutFunctionConcurrency","Resource":"$FN_ARN"}
]}
JSON
aws iam put-role-policy --role-name $GUARD_ROLE --policy-name switch-off-check --policy-document file://"$OUT/guard-inline.json" --profile $PROFILE
GUARD_ROLE_ARN=$(aws iam get-role --role-name $GUARD_ROLE --profile $PROFILE --query 'Role.Arn' --output text)
echo "waiting 10s for IAM propagation..."; sleep 10
GBUILD="$OUT/build-guard"; rm -rf "$GBUILD"; mkdir -p "$GBUILD"; cp "$HERE/lambda/cost_guard.py" "$GBUILD/"
( cd "$GBUILD" && zip -q -r "$OUT/guard.zip" . )
aws lambda create-function --function-name $GUARD_FN --runtime python3.12 --role "$GUARD_ROLE_ARN" \
  --handler cost_guard.handler --zip-file fileb://"$OUT/guard.zip" \
  --environment "Variables={TARGET_FUNCTION=$FN}" --timeout 10 --memory-size 128 \
  --tags project=pet-food-fraud $=A >/dev/null 2>"$OUT/06-guard-err.txt" \
  && echo "guard lambda created" || { echo "(exists, updating)"; \
     aws lambda update-function-code --function-name $GUARD_FN --zip-file fileb://"$OUT/guard.zip" $=A >/dev/null; }
GUARD_ARN=$(aws lambda get-function --function-name $GUARD_FN $=A --query 'Configuration.FunctionArn' --output text)
aws logs create-log-group --log-group-name /aws/lambda/$GUARD_FN $=A 2>/dev/null
aws logs put-retention-policy --log-group-name /aws/lambda/$GUARD_FN --retention-in-days 7 $=A

TOPIC_ARN=$(aws sns create-topic --name $TOPIC --tags Key=project,Value=pet-food-fraud $=A --query 'TopicArn' --output text)
cat > "$OUT/topic-policy.json" <<JSON
{ "Version":"2012-10-17","Statement":[
  {"Sid":"AllowBudgets","Effect":"Allow","Principal":{"Service":"budgets.amazonaws.com"},
   "Action":"SNS:Publish","Resource":"$TOPIC_ARN",
   "Condition":{"StringEquals":{"aws:SourceAccount":"$ACCOUNT"}}}
]}
JSON
aws sns set-topic-attributes --topic-arn "$TOPIC_ARN" --attribute-name Policy --attribute-value file://"$OUT/topic-policy.json" $=A
aws sns subscribe --topic-arn "$TOPIC_ARN" --protocol lambda --notification-endpoint "$GUARD_ARN" $=A >/dev/null
aws lambda add-permission --function-name $GUARD_FN --statement-id sns-invoke --action lambda:InvokeFunction \
  --principal sns.amazonaws.com --source-arn "$TOPIC_ARN" $=A >/dev/null 2>&1 || echo "(sns permission may exist)"

cat > "$OUT/budget.json" <<JSON
{ "BudgetName":"$BUDGET","BudgetType":"COST","TimeUnit":"MONTHLY",
  "BudgetLimit":{"Amount":"$BUDGET_USD","Unit":"USD"} }
JSON
cat > "$OUT/budget-notifications.json" <<JSON
[
 {"Notification":{"NotificationType":"ACTUAL","ComparisonOperator":"GREATER_THAN","Threshold":50,"ThresholdType":"PERCENTAGE"},
  "Subscribers":[{"SubscriptionType":"EMAIL","Address":"$ALERT_EMAIL"}]},
 {"Notification":{"NotificationType":"ACTUAL","ComparisonOperator":"GREATER_THAN","Threshold":80,"ThresholdType":"PERCENTAGE"},
  "Subscribers":[{"SubscriptionType":"EMAIL","Address":"$ALERT_EMAIL"},{"SubscriptionType":"SNS","Address":"$TOPIC_ARN"}]},
 {"Notification":{"NotificationType":"FORECASTED","ComparisonOperator":"GREATER_THAN","Threshold":100,"ThresholdType":"PERCENTAGE"},
  "Subscribers":[{"SubscriptionType":"EMAIL","Address":"$ALERT_EMAIL"}]}
]
JSON
aws budgets create-budget --account-id $ACCOUNT --budget file://"$OUT/budget.json" \
  --notifications-with-subscribers file://"$OUT/budget-notifications.json" --profile $PROFILE 2>"$OUT/06-budget-err.txt" \
  && echo "budget created ($BUDGET_USD USD/month)" || { echo "(budget may exist or failed:)"; head -c 300 "$OUT/06-budget-err.txt"; }

# -----------------------------------------------------------------------------
say "7. Smoke test"
sleep 3
curl -s -X POST "$ENDPOINT" -H 'content-type: application/json' \
  -d '{"email":"poonam.b+9001@gmail.com","address":"Mozartgasse 111","postcode":"50235"}'; echo
echo "\n=== DONE ==="
echo "1. Put this in site/assets/config.js  ->  API_URL: \"$ENDPOINT\""
echo "2. Redeploy the site:  zsh aws/deploy_site.sh"
echo "Off switch:  zsh aws/kill_switch.sh off      Status: zsh aws/kill_switch.sh status"
