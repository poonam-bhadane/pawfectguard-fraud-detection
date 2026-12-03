"""Automatic off switch. Subscribed to the budget's SNS topic.

When the budget alarm fires, set the check Lambda's reserved concurrency to 0.
Calls then fail fast, and the website falls back to its in-browser engine.
Turn it back on with aws/kill_switch.sh on.
"""
import os

import boto3

FUNCTION = os.environ["TARGET_FUNCTION"]
_lambda = boto3.client("lambda")


def handler(event, context):
    _lambda.put_function_concurrency(FunctionName=FUNCTION, ReservedConcurrentExecutions=0)
    print(f"cost guard fired: {FUNCTION} switched off")
    return {"switched_off": FUNCTION}
