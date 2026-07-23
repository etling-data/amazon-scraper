from bs4 import BeautifulSoup


class AmazonParser:
    ITEM_RAW_FIELDS = (
        "data-category",
        "data-csa-c-asin",
        "data-mlt-img-url",
    )

    def __init__(self, response, asin_list):
        self.response = response
        self.soup = BeautifulSoup(self.response.text, "html.parser")
        self.asin_list = asin_list

    def parse_page(self):
        items_list = []
        seen_asins = set()

        for element in self.soup.select("[data-csa-c-asin]"):
            asin = element.get("data-csa-c-asin")
            if not asin or asin in self.asin_list or asin in seen_asins:
                continue

            if not self._is_search_result_element(element):
                continue

            seen_asins.add(asin)
            item_payload_parsed = dict(element.attrs)
            if item_payload_parsed == {"class": ["puisg-col-inner"]}:
                continue

            items_list.append(item_payload_parsed)

        if items_list:
            return items_list

        return self._parse_page_from_puisg_rows()

    def _is_search_result_element(self, element):
        if element.get("data-csa-c-layout") in {"LIST", "GRID"}:
            return True

        element_classes = element.get("class", [])
        if isinstance(element_classes, str):
            element_classes = element_classes.split()

        class_names = " ".join(element_classes)
        if "alf-search-csa-instrumentation-wrapper" in class_names:
            return True
        if "more-like-this" in class_names:
            return True
        if element.get("data-mlt-img-url"):
            return True

        return False

    def _parse_page_from_puisg_rows(self):
        items_list = []

        for item_xml in self.soup.find_all(attrs={"class": "puisg-row"}):
            item_payload_raw = item_xml.find(attrs={"data-csa-c-asin": True})

            if not item_payload_raw:
                first_div = item_xml.find("div")
                if first_div:
                    item_payload_raw = first_div.find("div")

            if not item_payload_raw:
                continue

            asin = item_payload_raw.get("data-csa-c-asin")
            if not asin or asin in self.asin_list:
                continue

            item_payload_parsed = dict(item_payload_raw.attrs)
            if item_payload_parsed == {"class": ["puisg-col-inner"]}:
                continue

            items_list.append(item_payload_parsed)

        return items_list

    def if_pagination(self):
        pagination = self.soup.find('span', class_='s-pagination-next')
        if pagination:
            if 's-pagination-disabled' in pagination.get('class', []):
                return False
        return True

    def parse_item(self, item_raw):
        item_parsed = self.get_item_parsed(item_raw)
        return item_parsed

    def get_item_parsed(self, item_raw=None):
 
        item_parsed = self._normalize_item_raw(item_raw)

        top_highlights = self._extract_top_highlights()
        product_specifications = self._extract_product_specifications()
        product_information = self._extract_product_information()

        if top_highlights:
            item_parsed["top_highlights"] = top_highlights

        if product_specifications:
            item_parsed["product_specifications"] = product_specifications

        if product_information:
            if product_specifications:
                for key, value in product_information.items():
                    product_specifications.setdefault(key, value)
            else:
                item_parsed.update(product_information)

        return self._wrap_item_by_asin(item_parsed)

    def has_product_content(self):
        markers = (
            "productOverview_feature_div",
            "topHighlights-content",
            "productSpecifications-content",
            "prodDetails",
            "productDetails_feature_div",
            "productDetails_expanderSectionTables",
        )
        return any(self.soup.find(id=marker) for marker in markers)

    def _extract_top_highlights(self):
        top_highlights = self._extract_key_value_section(
            container=self.soup.find(id="topHighlights-content"),
            row_selector="div.a-row[class*='po-']",
        )
        if top_highlights:
            return top_highlights

        overview = self.soup.find(id="productOverview_feature_div")
        if not overview:
            return {}

        top_highlights = self._extract_key_value_section(
            container=overview,
            row_selector="tr",
            table_mode=True,
            overview_table_mode=True,
        )
        if top_highlights:
            return top_highlights

        return self._extract_key_value_section(
            container=overview,
            row_selector="div.a-row[class*='po-']",
        )

    def _extract_product_specifications(self):
        product_specifications = self._extract_key_value_section(
            container=self.soup.find(id="productSpecifications-content"),
            row_selector="table.prodDetTable tr",
            table_mode=True,
        )
        if product_specifications:
            return product_specifications

        return self._extract_key_value_section(
            container=self.soup.find(id="prodDetails"),
            row_selector="table.prodDetTable tr",
            table_mode=True,
        )

    def _extract_product_information(self):
        product_information = {}

        containers = [
            self.soup.find(id="productDetails_expanderSectionTables"),
            self.soup.find(id="prodDetails"),
            self.soup.find(id="productDetails_feature_div"),
        ]

        for container in containers:
            if not container:
                continue

            section_data = self._extract_key_value_section(
                container=container,
                row_selector="table.prodDetTable tr",
                table_mode=True,
            )
            product_information.update(section_data)

        return product_information

    def _wrap_item_by_asin(self, item_parsed):
        asin = item_parsed.pop("data-csa-c-asin", None)
        if not asin:
            asin = item_parsed.get("ASIN")
        if not asin:
            asin = item_parsed.get("product_specifications", {}).get("ASIN")

        if not asin:
            return item_parsed

        return {asin: item_parsed}

    def _normalize_item_raw(self, item_raw):
        if not item_raw:
            return {}

        normalized = {}
        for field in self.ITEM_RAW_FIELDS:
            if field not in item_raw:
                continue

            value = item_raw[field]
            if isinstance(value, list):
                value = value[0] if len(value) == 1 else " ".join(value)

            normalized[field] = value

        return normalized

    def _extract_key_value_section(
        self,
        container,
        row_selector,
        table_mode=False,
        overview_table_mode=False,
    ):
        if not container:
            return {}

        key_values = {}

        for row in container.select(row_selector):
            key, value = self._extract_row_key_value(
                row,
                table_mode=table_mode,
                overview_table_mode=overview_table_mode,
            )
            if key and value:
                key_values[key] = value

        return key_values

    def _extract_row_key_value(self, row, table_mode=False, overview_table_mode=False):
        if table_mode:
            if overview_table_mode:
                label = row.select_one("td span.a-text-bold")
                value = row.select_one("td span.po-break-word")
                if label and value:
                    return self._normalize_text(label.get_text()), self._normalize_text(
                        value.get_text(" ", strip=True)
                    )

            label = row.select_one("th.prodDetSectionEntry")
            value_cell = row.find("td")
            if label and value_cell:
                return self._normalize_text(label.get_text()), self._normalize_text(
                    value_cell.get_text(" ", strip=True)
                )
            return None, None

        label = row.select_one(
            ".a-span5 span.a-text-bold, .a-column:first-child span.a-text-bold"
        )
        value_column = row.select_one(
            ".a-span7, .a-column.a-span-last, .a-column:last-child"
        )
        if not label or not value_column:
            return None, None

        return self._normalize_text(label.get_text()), self._normalize_text(
            value_column.get_text(" ", strip=True)
        )

    @staticmethod
    def _normalize_text(text):
        return " ".join(text.split())
