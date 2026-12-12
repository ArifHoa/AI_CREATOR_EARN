from celery import shared_task
from django.utils import timezone


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def submit_ai_analysis(self, analysis_id):
    from apps.ai_engine.models import ProblemAnalysis
    from services.ai.providers import AIRequestService, DisabledAIProvider

    analysis = ProblemAnalysis.objects.filter(id=analysis_id).first()
    if analysis is None:
        return {"status": "missing"}
    analysis.status = ProblemAnalysis.Status.RUNNING
    analysis.save(update_fields=["status", "updated_at"])
    try:
        result = AIRequestService(DisabledAIProvider()).analyze(analysis.problem)
        analysis.result = result
        analysis.status = ProblemAnalysis.Status.COMPLETED
        analysis.save(update_fields=["result", "status", "updated_at"])
        return {"status": "completed", "analysis_id": str(analysis.id)}
    except Exception as exc:
        analysis.status = ProblemAnalysis.Status.FAILED
        analysis.error_message = str(exc)
        analysis.save(update_fields=["status", "error_message", "updated_at"])
        raise


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def submit_execution_job(self, job_id):
    from apps.workspace.models import ExecutionJob

    job = ExecutionJob.objects.filter(id=job_id).first()
    if job is None:
        return {"status": "missing"}
    job.status = ExecutionJob.Status.QUEUE
    job.save(update_fields=["status"])
    return {"status": "queued", "job_id": str(job.id)}


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def submit_data_analysis(self, organization_id, dataset_name, requested_by_id):
    from apps.audit.models import AuditLog
    from apps.accounts.models import User
    from apps.organizations.models import Organization

    organization = Organization.objects.filter(id=organization_id).first()
    user = User.objects.filter(id=requested_by_id).first()
    if organization:
        AuditLog.objects.create(
            organization=organization,
            user=user,
            action="data_analysis.job.completed",
            object_type="DataAnalysisJob",
            object_id=dataset_name,
            metadata={"status": "queued", "processed": False},
        )
    return {"status": "queued", "dataset": dataset_name}
