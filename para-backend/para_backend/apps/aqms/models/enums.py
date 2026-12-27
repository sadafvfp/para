from django.db import models
from django.utils.translation import gettext_lazy as _


class CredentialAuthStatus(models.TextChoices):
    UNKNOWN = "unknown", _("Unknown")
    VALID = "valid", _("Valid")
    EXPIRED = "expired", _("Expired")
    AUTH_FAILED = "auth_failed", _("Authentication Failed")
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable", _("Temporarily Unavailable")


class ConnectionHealth(models.TextChoices):
    UNKNOWN = "unknown", _("Unknown")
    HEALTHY = "healthy", _("Healthy")
    DEGRADED = "degraded", _("Degraded (Retrying)")
    AUTH_BLOCKED = "auth_blocked", _("Blocked (Credential Attention Needed)")
    ERROR = "error", _("Permanent Error (Attention Needed)")
    INACTIVE = "inactive", _("Inactive")


class ConnectionDataSource(models.TextChoices):
    INTERNAL_DB = "internal_db", _("Internal TimescaleDB Hourly CAGG")
    SHIRAZ_SARV = "shiraz_sarv", _("Shiraz Municipality SARV API")


class PendingHourStatus(models.TextChoices):
    PENDING = "pending", _("Pending")
    IN_FLIGHT = "in_flight", _("In Flight")
    RETRY_SCHEDULED = "retry_scheduled", _("Retry Scheduled")
    UNKNOWN_OUTCOME = "unknown_outcome", _("Unknown Outcome (Safe Overwrite Retry)")
    PAUSED_AUTH = "paused_auth", _("Paused (Credential Auth Required)")
    WAITING_DATA = "waiting_data", _("Waiting for Measurement Data")
    FAILED_PERMANENT = "failed_permanent", _("Permanent Failure")
    NEEDS_CORRECTION = "needs_correction", _("Needs Measurement Correction")


class EnqueueReason(models.TextChoices):
    SCHEDULED = "scheduled", _("Scheduled Hourly")
    GAP_RECOVERY = "gap_recovery", _("Gap Recovery")
    LATE_BATCH = "late_batch", _("Late Device Batch")
    MANUAL_BACKFILL = "manual_backfill", _("Manual Backfill")
    DATA_CORRECTION = "data_correction", _("Data Correction")


class AuthOutcome(models.TextChoices):
    SUCCESS = "success", _("Success")
    FAILED = "failed", _("Failed")
    CREDENTIAL_EXPIRED = "credential_expired", _("Credential Expired")
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable", _("Temporarily Unavailable")


class AuthTrigger(models.TextChoices):
    SUBMISSION = "submission", _("Submission")
    PERIODIC_RECHECK = "periodic_recheck", _("Periodic Recheck")
    MANUAL_TEST = "manual_test", _("Manual Test")


class SubmissionOutcome(models.TextChoices):
    SUCCESS = "success", _("Success")
    PARTIAL_SUCCESS = "partial_success", _("Partial Success")
    FAILED = "failed", _("Failed")
    UNKNOWN_OUTCOME = "unknown_outcome", _("Unknown Outcome")


class ScrapeOutcome(models.TextChoices):
    SUCCESS = "success", _("Success")
    PARTIAL_SUCCESS = "partial_success", _("Partial Success")
    FAILED = "failed", _("Failed")


class FailureStage(models.TextChoices):
    NONE = "", _("None")
    LOCAL_CONFIG = "local_config", _("Local Configuration")
    LOCAL_AGGREGATION = "local_aggregation", _("Local Measurement Aggregation")
    EXTERNAL_SOURCE = "external_source", _("External Data Source Fetch")
    PAYLOAD_ENCRYPTION = "payload_encryption", _("Payload Encryption")
    NETWORK_DNS = "network_dns", _("Network DNS Resolution")
    NETWORK_CONNECT = "network_connect", _("Network TCP Connection")
    NETWORK_TLS = "network_tls", _("Network TLS/SSL Handshake")
    HTTP_AUTH = "http_auth", _("HTTP Authentication")
    HTTP_SUBMIT = "http_submit", _("HTTP Data Submission")
    HTTP_SCRAPE = "http_scrape", _("HTTP AQMS Scraping")
    NETWORK_READ = "network_read", _("Network Read After Request Sent")
    AQMS_APPLICATION = "aqms_application", _("AQMS Application Validation")
    LOCAL_PERSISTENCE = "local_persistence", _("Local Database Persistence")
    UNEXPECTED = "unexpected", _("Unexpected Error")


class ErrorCategory(models.TextChoices):
    NONE = "", _("None")
    # Network / Transport
    DNS_RESOLUTION_FAILED = "dns_resolution_failed", _("DNS Resolution Failed")
    CONNECT_TIMEOUT = "connect_timeout", _("Connection Timeout")
    CONNECTION_REFUSED = "connection_refused", _("Connection Refused")
    NETWORK_UNREACHABLE = "network_unreachable", _("Network Unreachable")
    TCP_CONNECTION_ERROR = "tcp_connection_error", _("TCP Connection Error")
    TLS_CERTIFICATE_ERROR = "tls_certificate_error", _("TLS/SSL Certificate Error")
    PROXY_ERROR = "proxy_error", _("Proxy/Gateway Error")
    READ_TIMEOUT = "read_timeout", _("Read Timeout (Unknown Outcome)")
    RESPONSE_INCOMPLETE = "response_incomplete", _("Connection Dropped Reading Response")
    # HTTP / Remote Server
    BAD_REQUEST = "bad_request", _("HTTP 400 Bad Request")
    INVALID_CREDENTIALS = "invalid_credentials", _("Invalid Credentials")
    CREDENTIAL_EXPIRED = "credential_expired", _("Credential Expired")
    AUTH_REJECTED = "auth_rejected", _("Authentication / Authorization Rejected")
    TOKEN_EXPIRED = "token_expired", _("Access Token Expired (HTTP 404)")
    ENDPOINT_NOT_FOUND = "endpoint_not_found", _("HTTP 404 Endpoint Not Found")
    HTTP_REQUEST_TIMEOUT = "http_request_timeout", _("HTTP 408 Request Timeout")
    RATE_LIMITED = "rate_limited", _("HTTP 429 Rate Limited")
    REMOTE_SERVER_ERROR = "remote_server_error", _("Remote Server Error (5xx)")
    GATEWAY_TIMEOUT = "gateway_timeout", _("HTTP 504 Gateway Timeout")
    HTTP_CLIENT_ERROR = "http_client_error", _("Other HTTP 4xx Error")
    # Application / Payload
    AQMS_PAYLOAD_REJECTED = "aqms_payload_rejected", _("AQMS Payload Rejected")
    AQMS_EMPTY_CONFIRMATION = "aqms_empty_confirmation", _("AQMS Confirmed 0 Records")
    RESPONSE_DECRYPT_ERROR = "response_decrypt_error", _("AQMS Response Decryption Failed")
    RESPONSE_PARSE_ERROR = "response_parse_error", _("AQMS Response Parse Error")
    INVALID_STATION_ID = "invalid_station_id", _("Invalid AQMS Station ID")
    # Local
    CONFIG_ERROR = "config_error", _("Configuration / Secret Error")
    ENCRYPTION_ERROR = "encryption_error", _("Payload Encryption Error")
    INVALID_MEASUREMENT = "invalid_measurement", _("Invalid Local Measurement")
    AGGREGATION_ERROR = "aggregation_error", _("Local Aggregation Error")
    EXTERNAL_SOURCE_ERROR = "external_source_error", _("External Source Fetch Error")
    LOCAL_DB_ERROR = "local_db_error", _("Local Database Error")
    UNEXPECTED_ERROR = "unexpected_error", _("Unexpected Error")


class AQMSMeasurementGranularity(models.IntegerChoices):
    TWELVE_HOURS = 12, _("12 Hours (NowCast)")
    TWENTY_FOUR_HOURS = 24, _("24 Hours")
