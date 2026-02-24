"""EDQM CRS document downloader.

Downloads COA (Certificate of Analysis), MSDS (Material Safety Data Sheet),
and COO (Certificate of Origin) from https://crs.edqm.eu/.
"""

import time
import logging
from pathlib import Path
from dataclasses import dataclass, field

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

from src.config import EDQM_USERNAME, EDQM_PASSWORD, DOWNLOAD_DIR
from src.browser import create_browser

logger = logging.getLogger(__name__)

EDQM_BASE_URL = "https://crs.edqm.eu"
EDQM_LOGIN_URL = f"{EDQM_BASE_URL}/db/4DCGI/Login"
EDQM_SEARCH_URL = f"{EDQM_BASE_URL}/db/4DCGI/Search"


@dataclass
class DownloadResult:
    product_code: str
    doc_type: str
    success: bool
    file_path: str = ""
    error: str = ""


@dataclass
class EDQMDownloader:
    username: str = field(default_factory=lambda: EDQM_USERNAME)
    password: str = field(default_factory=lambda: EDQM_PASSWORD)
    download_dir: Path = field(default_factory=lambda: DOWNLOAD_DIR)
    _driver: object = field(default=None, repr=False)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()

    def start(self):
        subdir = self.download_dir / "edqm"
        subdir.mkdir(parents=True, exist_ok=True)
        self._driver = create_browser(subdir)
        logger.info("EDQM browser started")

    def stop(self):
        if self._driver:
            self._driver.quit()
            self._driver = None
            logger.info("EDQM browser stopped")

    def login(self) -> bool:
        """Log in to the EDQM CRS portal."""
        if not self.username or not self.password:
            logger.error("EDQM credentials not configured")
            return False

        try:
            self._driver.get(EDQM_LOGIN_URL)
            wait = WebDriverWait(self._driver, 15)

            user_field = wait.until(
                EC.presence_of_element_located((By.NAME, "vLogin"))
            )
            user_field.clear()
            user_field.send_keys(self.username)

            pass_field = self._driver.find_element(By.NAME, "vPassword")
            pass_field.clear()
            pass_field.send_keys(self.password)

            submit = self._driver.find_element(By.CSS_SELECTOR, "input[type='submit']")
            submit.click()

            time.sleep(3)

            if "Login" in self._driver.title:
                logger.error("EDQM login failed - still on login page")
                return False

            logger.info("EDQM login successful")
            return True

        except (TimeoutException, NoSuchElementException) as e:
            logger.error(f"EDQM login error: {e}")
            return False

    def search_product(self, product_code: str) -> bool:
        """Search for a product by its catalogue code."""
        try:
            self._driver.get(EDQM_SEARCH_URL)
            wait = WebDriverWait(self._driver, 15)

            search_field = wait.until(
                EC.presence_of_element_located((By.NAME, "vSearchCriteria"))
            )
            search_field.clear()
            search_field.send_keys(product_code)

            submit = self._driver.find_element(By.CSS_SELECTOR, "input[type='submit']")
            submit.click()

            time.sleep(3)
            logger.info(f"Searched for EDQM product: {product_code}")
            return True

        except (TimeoutException, NoSuchElementException) as e:
            logger.error(f"EDQM search error for {product_code}: {e}")
            return False

    def download_document(self, product_code: str, doc_type: str) -> DownloadResult:
        """Download a specific document type for a product.

        Args:
            product_code: EDQM catalogue code (e.g., "Y0001532")
            doc_type: One of "COA", "MSDS", "COO"
        """
        result = DownloadResult(product_code=product_code, doc_type=doc_type, success=False)

        try:
            link_texts = {
                "COA": "Certificate of Analysis",
                "MSDS": "Safety Data Sheet",
                "COO": "Certificate of Origin",
            }
            link_text = link_texts.get(doc_type.upper())
            if not link_text:
                result.error = f"Unknown document type: {doc_type}"
                return result

            wait = WebDriverWait(self._driver, 10)
            link = wait.until(
                EC.element_to_be_clickable((By.PARTIAL_LINK_TEXT, link_text))
            )
            link.click()

            downloaded = self._wait_for_download(product_code, doc_type)
            if downloaded:
                result.success = True
                result.file_path = str(downloaded)
                logger.info(f"Downloaded {doc_type} for {product_code}: {downloaded}")
            else:
                result.error = "Download timed out"
                logger.warning(f"Download timed out for {doc_type} of {product_code}")

        except (TimeoutException, NoSuchElementException) as e:
            result.error = str(e)
            logger.error(f"Failed to download {doc_type} for {product_code}: {e}")

        return result

    def download_all(self, product_code: str) -> list[DownloadResult]:
        """Download COA, MSDS, and COO for a given product."""
        results = []

        if not self.search_product(product_code):
            for doc_type in ("COA", "MSDS", "COO"):
                results.append(DownloadResult(
                    product_code=product_code,
                    doc_type=doc_type,
                    success=False,
                    error="Search failed",
                ))
            return results

        for doc_type in ("COA", "MSDS", "COO"):
            result = self.download_document(product_code, doc_type)
            results.append(result)
            self._driver.back()
            time.sleep(1)

        return results

    def _wait_for_download(self, product_code: str, doc_type: str, timeout: int = 30) -> Path | None:
        """Wait for a file to finish downloading."""
        dl_dir = self.download_dir / "edqm"
        start = time.time()
        while time.time() - start < timeout:
            for f in dl_dir.iterdir():
                if f.suffix == ".crdownload":
                    continue
                if product_code.lower() in f.name.lower() or doc_type.lower() in f.name.lower():
                    return f
            time.sleep(1)
        return None
