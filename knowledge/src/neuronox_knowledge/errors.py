class KnowledgeError(Exception):
    code = "knowledge_error"


class CatalogError(KnowledgeError):
    code = "catalog_error"


class PolicyViolation(KnowledgeError):
    """Raised when an action would break the licence / review policy."""
    code = "policy_violation"


class NotFound(KnowledgeError):
    code = "not_found"


class DownloadError(KnowledgeError):
    code = "download_error"

    def __init__(self, message, retryable=False, status=None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


class OverwriteRefused(KnowledgeError):
    code = "overwrite_refused"


class ChecksumMismatch(KnowledgeError):
    code = "checksum_mismatch"


class InvalidFile(KnowledgeError):
    code = "invalid_file"


class DuplicateDocument(KnowledgeError):
    code = "duplicate_document"


class IngestionError(KnowledgeError):
    code = "ingestion_error"
