
from backend.app.services.extraction_service import extract_cmr_fields


sample_ocr_text = """
CMR INTERNATIONAL CONSIGNMENT NOTE

CMR Number: 123456

Sender:
ABC Transport DOO
Skopje, North Macedonia

Consignee:
XYZ Logistics GmbH
Vienna, Austria

Carrier:
ABC Transport DOO
Skopje, North Macedonia

Place of loading: Skopje
Date of loading: 2026-11-25

Place of delivery: Vienna
Date of delivery: 2026-11-27

Goods: Electronic equipment
Number of packages: 12
Gross weight: 2500 kg

Vehicle registration: SK-1234-AB
Trailer registration: SK-5678-XY
"""

result = extract_cmr_fields(sample_ocr_text)

print("\nEXTRACTED CMR DATA:")
print(result.model_dump_json(indent=2))
