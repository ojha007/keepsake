"""Last month's actual AWS bill, for Storage & savings: fetched once a month from Cost Explorer (each request costs
US$0.01, so it's never asked more often). It's the whole AWS account, so it's only shown in a family's own
Keepsake, never in hosted mode (OPEN_SIGNUP), where the bill isn't any one family's business."""
from __future__ import annotations

import datetime as dt
import json
import os

import boto3

import store

OPEN_SIGNUP = os.environ.get("OPEN_SIGNUP", "false") == "true"
READY_DAY = 3  # AWS finishes last month's figures over the first couple of days
TOP = 6


def _months(today: dt.date) -> tuple[str, str, str]:
    """(YYYY-MM of last month, its first day, this month's first day)."""
    first = today.replace(day=1)
    prev = (first - dt.timedelta(days=1)).replace(day=1)
    return prev.strftime("%Y-%m"), prev.isoformat(), first.isoformat()


def update(today: dt.date | None = None, ce=None) -> dict:
    """Daily job: fetch last month's bill if it's ready and not fetched yet."""
    if OPEN_SIGNUP:
        return {"skipped": "hosted"}
    today = today or dt.datetime.now(dt.timezone.utc).date()
    month, start, end = _months(today)
    if today.day < READY_DAY or store.get("BILL", month):
        return {"month": month, "fetched": False}
    ce = ce or boto3.client("ce", region_name="us-east-1")  # Cost Explorer only answers in us-east-1
    r = ce.get_cost_and_usage(TimePeriod={"Start": start, "End": end}, Granularity="MONTHLY", Metrics=["UnblendedCost"],
                              GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}])
    groups = (r.get("ResultsByTime") or [{}])[0].get("Groups", [])
    lines = sorted(((g["Keys"][0], float(g["Metrics"]["UnblendedCost"]["Amount"])) for g in groups), key=lambda x: -x[1])
    total = sum(v for _, v in lines)
    unit = (groups[0]["Metrics"]["UnblendedCost"].get("Unit") if groups else None) or "USD"
    top = [{"service": _short(k), "usd": round(v, 2)} for k, v in lines[:TOP] if v >= 0.01]
    rest = round(total - sum(x["usd"] for x in top), 2)
    if rest >= 0.01:
        top.append({"service": "Everything else", "usd": rest})
    store.table().put_item(Item=store.to_dynamo({"pk": "BILL", "sk": month, "month": month, "total": round(total, 2),
                                                 "unit": unit, "lines": top, "fetched": store.now()}))
    print(json.dumps({"level": "info", "msg": "bill fetched", "month": month, "total": round(total, 2)}))
    return {"month": month, "fetched": True}


def latest() -> dict | None:
    """The most recent month fetched, for the app."""
    if OPEN_SIGNUP:
        return None
    from boto3.dynamodb.conditions import Key

    rows = store.table().query(KeyConditionExpression=Key("pk").eq("BILL"), ScanIndexForward=False, Limit=1)["Items"]
    if not rows:
        return None
    b = store.from_dynamo(rows[0])
    return {"month": b["month"], "total": b["total"], "unit": b.get("unit", "USD"), "lines": b.get("lines", [])}


def _short(service: str) -> str:
    """AWS's long service names, in a few words."""
    names = {"Amazon Elastic Container Service": "Archive runs (Fargate)", "Amazon Simple Storage Service": "Storage (S3)",
             "Amazon DynamoDB": "Database (DynamoDB)", "Tax": "Tax", "AWS Lambda": "Web app (Lambda)",
             "Amazon Virtual Private Cloud": "Network (public IPs)", "Amazon EC2 Container Registry (ECR)": "App images (ECR)",
             "Amazon CloudFront": "Web delivery (CloudFront)", "AmazonCloudWatch": "Logs and alarms (CloudWatch)",
             "Amazon API Gateway": "API Gateway", "Amazon Simple Notification Service": "Alerts (SNS)"}
    return names.get(service, service.replace("Amazon ", "").replace("AWS ", ""))
