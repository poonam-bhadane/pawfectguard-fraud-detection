#!/bin/zsh
# =============================================================================
# Off switch for the live API. The website keeps working: the Try-it page
# falls back to the in-browser engine when the API fails.
#
#   zsh aws/kill_switch.sh off      # reserved concurrency 0: every call is rejected, no Lambda cost
#   zsh aws/kill_switch.sh on       # back to normal
#   zsh aws/kill_switch.sh status
# =============================================================================
set -u
PROFILE=${AWS_PROFILE:?"Set AWS_PROFILE first, e.g. export AWS_PROFILE=my-sso-profile"}
REGION=us-east-1
FN=pfg-check
A="--profile $PROFILE --region $REGION"
case "${1:-status}" in
  off)
    aws lambda put-function-concurrency --function-name $FN --reserved-concurrent-executions 0 $=A >/dev/null \
      && echo "API is OFF. The site will use the in-browser engine." ;;
  on)
    aws lambda put-function-concurrency --function-name $FN --reserved-concurrent-executions 5 $=A >/dev/null 2>&1 \
      || aws lambda delete-function-concurrency --function-name $FN $=A
    echo "API is ON (API Gateway still throttles to 2 requests per second)." ;;
  status)
    C=$(aws lambda get-function-concurrency --function-name $FN $=A --query 'ReservedConcurrentExecutions' --output text 2>/dev/null)
    if [[ "$C" == "0" ]]; then echo "API is OFF (reserved concurrency 0)."; else echo "API is ON (reserved concurrency: ${C:-none})."; fi ;;
  *) echo "usage: kill_switch.sh off|on|status"; exit 1 ;;
esac
