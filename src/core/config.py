#!/usr/bin/env python3
"""
Configuration Module

This module handles configuration loading and management for the bounty finder application.
It provides access to:
- GitHub API tokens
- Tracked repositories and organizations
- Constants and settings

The configuration is loaded from files in the bounties directory and environment variables.
"""

import os
import json
import logging
from pathlib import Path
from typing import Dict, List, Any, Optional, Union

from dotenv import load_dotenv

# Configure logging
logger = logging.getLogger(__name__)

class BountyConfig:
    """
    Configuration handler for the bounty finder application.
    Manages loading configuration from files and environment variables.
    """
    
    def __init__(self, bounties_dir: Union[str, Path] = 'bounties'):
        """
        Initialize the configuration handler.
        
        Args:
            bounties_dir: Directory where bounty files are stored
        """
        self.bounties_dir = Path(bounties_dir)
        self.github_token = self._get_github_token()
        self.constants = self._load_constants()
        
    def _get_github_token(self) -> Optional[str]:
        """
        Get GitHub token from environment variable or local .env files.
        
        Returns:
            GitHub token or None if not found
        """
        for env_path in (Path("src") / ".env", Path(".env")):
            if env_path.exists():
                load_dotenv(env_path, override=False)

        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("github_token")
        if token:
            logger.info("GitHub token loaded from environment")
            return token

        logger.error("GITHUB_TOKEN environment variable or .env file entry is required")
        return None
    
    def _load_constants(self) -> Dict[str, Any]:
        """
        Load constants from the JSON configuration file.
        
        Returns:
            Dictionary of constants
        """
        constants_path = Path('src/config/constants.json')
        try:
            with open(constants_path, 'r', encoding='utf-8') as f:
                constants = json.load(f)
                logger.info(f"Loaded constants from {constants_path}")
                return constants
        except Exception as e:
            logger.warning(f"Error loading constants from {constants_path}: {e}")
            return {}

    def _load_json_config(self, filename: str, fields: tuple[str, ...]) -> List[Dict[str, str]]:
        """Abort malformed scans. A missing source list must never look like zero projects."""
        path = Path("src/config") / filename
        if not path.exists():
            path = self.bounties_dir / filename
        entries = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(entries, list) or any(
            not isinstance(entry, dict)
            or any(not isinstance(entry.get(key), str) or not entry[key].strip() for key in fields)
            for entry in entries
        ):
            raise ValueError(f"Expected a list of entries with {', '.join(fields)} in {filename}")
        return entries

    def load_tracked_repos(self) -> List[Dict[str, str]]:
        """
        Load tracked repositories from configuration file.
        
        Returns:
            List of repository objects with 'owner' and 'repo' keys
        """
        return self._load_json_config('tracked_repos.json', ('owner', 'repo'))

    def load_tracked_orgs(self) -> List[Dict[str, str]]:
        """
        Load tracked organizations from configuration file.
        
        Returns:
            List of organization objects with 'org' key
        """
        return self._load_json_config('tracked_orgs.json', ('org',))

    def is_valid(self) -> bool:
        """
        Check if the configuration is valid for running the application.
        
        Returns:
            True if the configuration is valid, False otherwise
        """
        if self.github_token is None:
            logger.error("Invalid configuration: Missing GitHub token")
            return False
            
        repos = self.load_tracked_repos()
        orgs = self.load_tracked_orgs()
        if not repos and not orgs:
            logger.error("Invalid configuration: No tracked repositories or organizations")
            return False
        return True
    
    def ensure_directories(self) -> None:
        """
        Ensure that all required directories exist.
        Creates them if they don't exist.
        """
        # Main bounties directory
        os.makedirs(self.bounties_dir, exist_ok=True)
        
        # Subdirectories
        subdirs = ['by_language', 'by_currency', 'by_org']
        for subdir in subdirs:
            os.makedirs(self.bounties_dir / subdir, exist_ok=True)
            
        logger.info("Ensured all required directories exist")
