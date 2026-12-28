from django.db import models


class Report(models.Model):
    id = models.CharField(max_length=64, primary_key=True)
    title = models.CharField(max_length=256)
    type = models.CharField(max_length=64, db_index=True)
    generated_date = models.CharField(max_length=64)
    author = models.CharField(max_length=128, default="Autonomous AI Engine")
    total_incidents = models.IntegerField(default=0)
    critical_events = models.IntegerField(default=0)
    avg_risk_score = models.IntegerField(default=0)
    summary_text = models.TextField()
    format = models.CharField(max_length=64, default="PDF, CSV")
    file_size = models.CharField(max_length=32, default="1.5 MB")
    timeframe = models.CharField(max_length=64, default="Last 24 Hours")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.id} - {self.title}"

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "type": self.type,
            "generatedDate": self.generated_date,
            "author": self.author,
            "totalIncidents": self.total_incidents,
            "criticalEvents": self.critical_events,
            "avgRiskScore": self.avg_risk_score,
            "summaryText": self.summary_text,
            "format": self.format,
            "fileSize": self.file_size,
            "timeframe": self.timeframe,
        }
