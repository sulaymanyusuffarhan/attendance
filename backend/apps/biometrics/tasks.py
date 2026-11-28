from celery import shared_task

from .services import execute_report_processing


@shared_task(name="biometrics.process_uploaded_report_task")
def process_uploaded_report_task(report_id: int, triggered_by_id: int = None):
    job = execute_report_processing(report_id=report_id, triggered_by_id=triggered_by_id)
    return {"report_id": report_id, "job_id": job.id, "status": job.status}
