# yquoter/core/exceptions.py
# Copyright 2025 Yodeesy
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#     http://www.apache.org/licenses/LICENSE-2.0

"""Custom exception hierarchy for Yquoter."""


class YquoterError(Exception):
    """Base exception class for all Yquoter custom errors.

    All project-specific exceptions inherit from this class so callers can
    catch a single base exception for all known library errors.
    """


class CodeFormatError(YquoterError, ValueError):
    """Raised when a stock code format cannot be recognized or processed."""


class CacheError(YquoterError):
    """Base exception for cache-related errors."""


class CacheSaveError(CacheError):
    """Raised when saving a cache file fails."""


class CacheDirectoryError(CacheError):
    """Raised when a cache directory cannot be created."""


class ConfigError(YquoterError):
    """Raised when a configuration item is missing or malformed."""


class DateFormatError(YquoterError, ValueError):
    """Raised when a date string format cannot be recognized or processed."""


class DataSourceError(YquoterError):
    """Raised for errors related to data source resolution or capabilities."""


class DataFetchError(YquoterError):
    """Raised when fetching data from an external source fails."""


class DataFormatError(YquoterError):
    """Raised when fetched data does not conform to the expected schema."""


class IndicatorCalculationError(YquoterError):
    """Raised when a technical indicator calculation fails."""


class ParameterError(YquoterError, ValueError):
    """Raised when API parameters are invalid."""


class PathNotFoundError(YquoterError, FileNotFoundError):
    """Raised when a required file or directory path does not exist."""


class PlotLibImportError(YquoterError):
    """Raised when importing matplotlib or mplfinance fails."""


class TuShareAPIError(YquoterError):
    """Raised when the Tushare token is invalid or lacks permissions."""


class TuShareNotImportableError(YquoterError):
    """Raised when the optional tushare package is not installed."""
