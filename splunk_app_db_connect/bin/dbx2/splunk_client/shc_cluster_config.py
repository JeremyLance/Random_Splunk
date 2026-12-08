import os, sys
import json
import splunklib.client as client
from dbx2.logger import logger


class ShcClusterConfig(client.Entity):
    def __init__(self, service, **kwargs):
        kwargs.update({"skip_refresh": True})
        client.Entity.__init__(self, service, "shcluster/config", **kwargs)

    def is_clustering_enabled(self):
        # DBX-1741 - don't check for clustering if we are not on enterprise
        is_enterprise = self._is_enterprise_product()
        if is_enterprise is False:
            return False
        mode = self.content["mode"]
        enabled = is_enterprise and mode != "disabled"
        logger.debug(
            "feature=search_head_cluster action=is_clustering_enabled "
            + "message=retrieve shc clustering, clustering_mode=%s, clustering_enabled=%s",
            mode,
            enabled,
        )
        return enabled

    def _is_enterprise_product(self):
        server_info = self.service.info()
        product_type = server_info["product_type"]
        is_enterprise = product_type == "enterprise"
        logger.debug(
            "feature=search_head_cluster action=is_enterprise_product "
            + "message=checking if product type is enterprise: product_type=%s, is_enterprise=%s",
            product_type,
            is_enterprise,
        )
        return is_enterprise
