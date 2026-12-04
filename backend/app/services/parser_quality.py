import json
from sqlalchemy import select
from backend.app.models import ParserQualityReport


def quality_result(session,site='amazon_us',version=None):
    query=select(ParserQualityReport).where(ParserQualityReport.site==site)
    if version:query=query.where(ParserQualityReport.adapter_version==version)
    row=session.scalar(query.order_by(ParserQualityReport.created_at.desc()).limit(1))
    if not row:return dict(status='未验收',sample_count=0,accuracy=None,recall=None,note='尚无人工确认的完整主图库验收报告，不推测图库完整率')
    return quality_report_payload(row)


def quality_report_payload(row):
    report=json.loads(row.report_json)
    return dict(status='已验收' if row.passed else '未验收',sample_count=report['sample_count'],accuracy=report['precision'],recall=report['gallery_recall'],adapter_version=row.adapter_version,created_at=row.created_at.isoformat(),reviewed_by=row.reviewed_by,note='依据管理员确认的标注集和真实联网验收报告',report=report)
