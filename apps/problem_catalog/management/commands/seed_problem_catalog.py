from django.core.management.base import BaseCommand
from django.utils.text import slugify

from apps.problem_catalog.models import ProblemCategory, ProblemTemplate


CATALOG = {
    "Cybersecurity & Digital Security": [
        "Suspicious Account Takeover", "Exposed API Credentials", "Malware Endpoint Incident",
        "Data Exfiltration Investigation", "Privileged Access Misconfiguration", "Ransomware Recovery",
        "Security Log Gap", "Weak Authentication Controls", "Supply Chain Dependency Risk",
        "Secret Leakage in Source Code",
    ],
    "Artificial Intelligence & Machine Learning": [
        "Model Drift Detection", "Training Data Quality Failure", "Bias in Decision Models",
        "ML Pipeline Reproducibility", "Model Explainability Gap", "Text Classification Degradation",
        "Data Poisoning Suspected", "Inference Latency Excess", "Computer Vision Accuracy Loss",
        "ML Model Deployment Risk",
    ],
    "Cloud Computing & Server Infrastructure": [
        "Server Resource Exhaustion", "Container Startup Failure", "Cloud Cost Spike",
        "Deployment Rollback Failure", "Availability Zone Outage", "Kubernetes Scheduling Failure",
        "Storage Capacity Incident", "Infrastructure Configuration Drift", "Service Discovery Failure",
        "Disaster Recovery Validation",
    ],
    "Big Data & Database Engineering": [
        "Slow Database Queries", "Data Pipeline Backlog", "Database Replication Lag",
        "Duplicate Data Records", "Missing Data Quality Rules", "Data Warehouse Schema Conflict",
        "Database Deadlock Pattern", "Large Table Migration Risk", "Data Lineage Unavailable",
        "Analytics Result Reconciliation",
    ],
    "Networking & Internet Infrastructure": [
        "Intermittent Network Latency", "Packet Loss Investigation", "DNS Resolution Failure",
        "Network Routing Loop", "Bandwidth Saturation", "TLS Connectivity Failure",
        "Firewall Policy Conflict", "Load Balancer Health Failure", "CDN Cache Anomaly",
        "BGP Route Instability",
    ],
    "Software Engineering & Legacy Systems": [
        "Legacy System Integration Failure", "Unstable Production Regression", "Monolith Performance Bottleneck",
        "Dependency Upgrade Conflict", "Memory Leak Investigation", "Unhandled Exception Pattern",
        "Build Pipeline Instability", "API Compatibility Break", "Technical Debt Risk",
        "Legacy Data Migration Failure",
    ],
    "Robotics & Automation": [
        "Sensor Data Synchronization", "Navigation Algorithm Drift", "Robotic Arm Calibration",
        "Automation Control Failure", "Obstacle Detection Accuracy", "Fleet Coordination Latency",
        "Telemetry Loss", "Safety Interlock Review", "Robot Localization Error",
        "Simulation-Reality Gap",
    ],
    "Search Engine & Information Retrieval": [
        "Search Relevance Degradation", "Indexing Pipeline Failure", "Duplicate Search Results",
        "Search Ranking Bias", "Query Understanding Failure", "Autocomplete Quality Loss",
        "Faceted Search Inconsistency", "Document Retrieval Latency", "Index Shard Imbalance",
        "Retrieval Evaluation Gap",
    ],
    "E-commerce & Global Logistics": [
        "Checkout Conversion Failure", "Inventory Synchronization Delay", "Payment Reconciliation Gap",
        "Order Routing Inefficiency", "Fraud Transaction Pattern", "Shipping Cost Variance",
        "Catalog Localization Error", "Returns Workflow Failure", "Supply Chain Delay Prediction",
        "Global Tax Calculation Conflict",
    ],
    "Space Technology": [
        "Satellite Telemetry Anomaly", "Orbital Data Quality Gap", "Mission Simulation Failure",
        "Ground Station Connectivity", "Sensor Calibration Drift", "Satellite Attitude Estimation",
        "Launch Data Reconciliation", "Spacecraft Fault Detection", "Communication Link Degradation",
        "Mission Software Regression",
    ],
}


class Command(BaseCommand):
    help = "Seed or update the initial 100-problem catalog"

    def handle(self, *args, **options):
        problem_id = 1
        for sort_order, (category_name, titles) in enumerate(CATALOG.items(), start=1):
            category, _ = ProblemCategory.objects.update_or_create(
                slug=slugify(category_name),
                defaults={
                    "name": category_name,
                    "description": f"Technology challenges in {category_name}.",
                    "sort_order": sort_order,
                },
            )
            for index, title in enumerate(titles, start=1):
                if problem_id <= 50:
                    solution_type = ProblemTemplate.SolutionType.SOFTWARE
                    if problem_id % 5 == 0:
                        solution_type = ProblemTemplate.SolutionType.SOFTWARE_WEB
                else:
                    solution_type = ProblemTemplate.SolutionType.SOFTWARE_WEB
                    if problem_id % 7 == 0:
                        solution_type = ProblemTemplate.SolutionType.INFRA_RESEARCH
                complexity = "low" if index in (1, 2) else "medium" if index <= 7 else "high"
                risk = "low" if index in (1, 2) else "medium" if index <= 7 else "high"
                ProblemTemplate.objects.update_or_create(
                    problem_id=problem_id,
                    defaults={
                        "category": category,
                        "title": title,
                        "slug": slugify(title),
                        "explanation": (
                            f"{title} is a technology problem in {category_name}. "
                            "The platform should inspect authorized evidence, separate observable facts "
                            "from hypotheses, identify likely root causes and propose a verifiable solution."
                        ),
                        "symptoms": "Unexpected behavior, repeated failures, degraded quality or measurable service-impact symptoms.",
                        "root_causes": "Configuration or integration issues, invalid assumptions, data quality problems, resource constraints or implementation defects.",
                        "required_data": "Authorized logs, configuration, source code, metrics, test records and reproducible evidence.",
                        "required_technologies": f"{category_name}; relevant software, APIs, databases or infrastructure tools.",
                        "required_tools": "Static analysis, diagnostics, testing tools and review instrumentation.",
                        "analysis_workflow": "Validate evidence; reproduce safely; isolate variables; compare baselines; rank hypotheses; define corrective actions and tests.",
                        "solution_approaches": "A least-risk corrective implementation, controlled configuration change, monitoring improvement or documented manual review.",
                        "testing_methods": "Unit, integration, regression and performance tests where applicable; verify limitations and expected impact.",
                        "expected_deliverables": "Analysis report, solution plan, versioned artifacts, test report and manual verification checklist.",
                        "limitations": "Results depend on evidence quality and authorized access. No conclusion or production change should be assumed verified without tests and review.",
                        "risk_level": risk,
                        "complexity": complexity,
                        "solution_type": solution_type,
                        "is_active": True,
                    },
                )
                problem_id += 1
        self.stdout.write(self.style.SUCCESS("Seeded 100 problem catalog records."))
