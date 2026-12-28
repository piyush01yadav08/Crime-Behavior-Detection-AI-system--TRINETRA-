from django.urls import path
from .views import (
    SummaryAnalyticsAPIView,
    AlertsOverTimeAPIView,
    BehaviorDistributionAPIView,
    RiskLevelsDistributionAPIView,
    CameraIncidentsAPIView,
    LocationDistributionAPIView,
    ReportListCreateAPIView,
    ReportExportAPIView,
    InsightsAPIView,
)

urlpatterns = [
    path("summary/", SummaryAnalyticsAPIView.as_view(), name="analytics-summary"),
    path("summary", SummaryAnalyticsAPIView.as_view(), name="analytics-summary-noslash"),
    path("alerts-over-time/", AlertsOverTimeAPIView.as_view(), name="analytics-alerts-over-time"),
    path("alerts-over-time", AlertsOverTimeAPIView.as_view(), name="analytics-alerts-over-time-noslash"),
    path("behaviors/", BehaviorDistributionAPIView.as_view(), name="analytics-behaviors"),
    path("behaviors", BehaviorDistributionAPIView.as_view(), name="analytics-behaviors-noslash"),
    path("risk-levels/", RiskLevelsDistributionAPIView.as_view(), name="analytics-risk-levels"),
    path("risk-levels", RiskLevelsDistributionAPIView.as_view(), name="analytics-risk-levels-noslash"),
    path("camera-incidents/", CameraIncidentsAPIView.as_view(), name="analytics-camera-incidents"),
    path("camera-incidents", CameraIncidentsAPIView.as_view(), name="analytics-camera-incidents-noslash"),
    path("locations/", LocationDistributionAPIView.as_view(), name="analytics-locations"),
    path("locations", LocationDistributionAPIView.as_view(), name="analytics-locations-noslash"),
    path("reports/", ReportListCreateAPIView.as_view(), name="analytics-reports"),
    path("reports", ReportListCreateAPIView.as_view(), name="analytics-reports-noslash"),
    path("reports/<str:report_id>/export/", ReportExportAPIView.as_view(), name="analytics-report-export"),
    path("reports/<str:report_id>/export", ReportExportAPIView.as_view(), name="analytics-report-export-noslash"),
    path("insights/", InsightsAPIView.as_view(), name="analytics-insights"),
    path("insights", InsightsAPIView.as_view(), name="analytics-insights-noslash"),
]
