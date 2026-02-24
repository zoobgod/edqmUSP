"""USP Reference Standards document downloader.

Downloads COA (Certificate of Analysis) and related documents
from https://store.usp.org/.
"""

import time
import logging
from pathlib import Path
from dataclasses import dataclass, field

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException

from src.config import USP_USERNAME, USP_PASSWORD, DOWNLOAD_DIR
from src.browser import create_browser

logger = logging.getLogger(__name__)

USP_BASE_URL = "https://store.usp.org"
USP_LOGIN_URL = f"{USP_BASE_URL}/login"
USP_SEARCH_URL = f"{USP_BASE_URL}/catalogsearch/result/"


@dataclass
class DownloadResult:
    product_code: str
    doc_type: str
    success: bool
    file_path: str = ""
    error: str = ""


@dataclass
class USPDownloader:
    username: str = field(default_factory=lambda: USP_USERNAME)
    password: str = field(default_factory=lambda: USP_PASSWORD)
    download_dir: Path = field(default_factory=lambda: DOWNLOAD_DIR)
    _driver: object = field(default=None, repr=False)

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *args):
        self.stop()

    def start(self):
        subdir = self.download_dir / "usp"
        subdir.mkdir(parents=True, exist_ok=True)
        self._driver = create_browser(subdir)
        logger.info("USP browser started")

    def stop(self):
        if self._driver:
            self._driver.quit()
            self._driver = None
            logger.info("USP browser stopped")

    def login(self) -> bool:
        """Log in to the USP store."""
        if not self.username or not self.password:
            logger.error("USP credentials not configured")
            return False

        try:
            self._driver.get(USP_LOGIN_URL)
            wait = WebDriverWait(self._driver, 15)

            email_field = wait.until(
                EC.presence_of_element_located((By.ID, "email"))
            )
            email_field.clear()
            email_field.send_keys(self.username)

            pass_field = self._driver.find_element(By.ID, "pass")
            pass_field.clear()
            pass_field.send_keys(self.password)

            submit = self._driver.find_element(By.ID, "send2")
            submit.click()

            time.sleep(3)

            if "login" in self._driver.current_url.lower():
                logger.error("USP login failed - still on login page")
                return False

            logger.info("USP login successful")
            return True

        except (TimeoutException, NoSuchElementException) as e:
            logger.error(f"USP login error: {e}")
            return False

    def search_product(self, product_code: str) -> bool:
        """Search for a USP reference standard by catalogue number."""
        try:
            search_url = f"{USP_SEARCH_URL}?q={product_code}"
            self._driver.get(search_url)
            wait = WebDriverWait(self._driver, 15)

            wait.until(
                EC.presence_of_element_located((By.CSS_SELECTOR, ".search.results"))
            )

            try:
                product_link = self._driver.find_element(
                    By.CSS_SELECTOR, ".product-item-link"
                )
                product_link.click()
                time.sleep(3)
                logger.info(f"Found USP product: {product_code}")
                return True
            except NoSuchElementException:
                logger.warning(f"No USP results for: {product_code}")
                return False

        except TimeoutException as e:
            logger.error(f"USP search timeout for {product_code}: {e}")
            return False

    def download_document(self, product_code: str, doc_type: str) -> DownloadResult:
        """Download a specific document type for a product.

        Args:
            product_code: USP catalogue number (e.g., "1134357")
            doc_type: One of "COA", "MSDS"
        """
        result = DownloadResult(product_code=product_code, doc_type=doc_type, success=False)

        try:
            link_patterns = {
                "COA": ["certificate of analysis", "coa"],
                "MSDS": ["safety data sheet", "sds", "msds"],
            }
            patterns = link_patterns.get(doc_type.upper())
            if not patterns:
                result.error = f"Unknown document type for USP: {doc_type}"
                return result

            links = self._driver.find_elements(By.TAG_NAME, "a")
            target_link = None
            for link in links:
                text = link.text.lower()
                href = (link.get_attribute("href") or "").lower()
                if any(p in text or p in href for p in patterns):
                    target_link = link
                    break

            if not target_link:
                result.error = f"{doc_type} link not found on page"
                logger.warning(f"{doc_type} link not found for {product_code}")
                return result

            target_link.click()
            time.sleep(2)

            downloaded = self._wait_for_download(product_code, doc_type)
            if downloaded:
                result.success = True
                result.file_path = str(downloaded)
                logger.info(f"Downloaded {doc_type} for {product_code}: {downloaded}")
            else:
                result.error = "Download timed out"
                logger.warning(f"Download timed out for {doc_type} of {product_code}")

        except Exception as e:
            result.error = str(e)
            logger.error(f"Failed to download {doc_type} for {product_code}: {e}")

        return result

    def download_all(self, product_code: str) -> list[DownloadResult]:
        """Download COA and MSDS for a given USP product."""
        results = []

        if not self.search_product(product_code):
            for doc_type in ("COA", "MSDS"):
                results.append(DownloadResult(
                    product_code=product_code,
                    doc_type=doc_type,
                    success=False,
                    error="Search failed",
                ))
            return results

        for doc_type in ("COA", "MSDS"):
            result = self.download_document(product_code, doc_type)
            results.append(result)

        return results

    def _wait_for_download(self, product_code: str, doc_type: str, timeout: int = 30) -> Path | None:
        """Wait for a file to finish downloading."""
        dl_dir = self.download_dir / "usp"
        start = time.time()
        while time.time() - start < timeout:
            for f in dl_dir.iterdir():
                if f.suffix == ".crdownload":
                    continue
                if product_code.lower() in f.name.lower() or doc_type.lower() in f.name.lower():
                    return f
            time.sleep(1)
        return None
