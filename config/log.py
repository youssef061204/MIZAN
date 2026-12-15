import logging


class StatusOnly(logging.Formatter):
    """Omit request data, paths, traceback text and error details from production logs."""

    def format(self, record):
        status = getattr(record, "status_code", "-")
        return f"{self.formatTime(record)} {record.levelname} {record.name} {status}"
