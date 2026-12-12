from abc import ABC, abstractmethod


class ExecutionService(ABC):
    @abstractmethod
    def submit(self, job):
        raise NotImplementedError

    @abstractmethod
    def cancel(self, job):
        raise NotImplementedError


class InternalSandboxExecutionService(ExecutionService):
    def submit(self, job):
        job.logs = (
            "Execution was not started: web-process execution is disabled. "
            "Configure and register a separate isolated worker."
        )
        job.status = "failed"
        job.save(update_fields=["logs", "status"])
        return job

    def cancel(self, job):
        job.status = "cancelled"
        job.save(update_fields=["status"])
        return job


class ExternalWorkerExecutionService(ExecutionService):
    def submit(self, job):
        job.status = "queued"
        job.signed_request = "signed-worker-request-ready"
        job.save(update_fields=["status", "signed_request"])
        return job

    def cancel(self, job):
        job.status = "cancelled"
        job.save(update_fields=["status"])
        return job


class DataAnalysisInterface(ABC):
    @abstractmethod
    def analyze(self, data):
        raise NotImplementedError


class CybersecurityInterface(ABC):
    @abstractmethod
    def scan(self, authorized_target):
        raise NotImplementedError


class InfrastructureInterface(ABC):
    @abstractmethod
    def analyze(self, authorized_metrics):
        raise NotImplementedError


class NetworkingInterface(ABC):
    @abstractmethod
    def analyze(self, authorized_metrics):
        raise NotImplementedError


class RoboticsInterface(ABC):
    @abstractmethod
    def analyze(self, authorized_dataset):
        raise NotImplementedError
