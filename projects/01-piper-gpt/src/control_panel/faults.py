"""Hardware faults must escape the collector's recoverable Exception handler."""
class HardwareFault(BaseException):pass
class StopRequested(BaseException):pass
