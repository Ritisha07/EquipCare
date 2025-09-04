import hmac
import hashlib
import base64

class EsewaPayment:
    def __init__(
        self,
        product_code="EPAYTEST",
        success_url="http://localhost:5000/success/",
        failure_url="http://localhost:5000/failure/",
        amount=0,
        tax_amount=0,
        total_amount=0,
        product_service_charge=0,
        product_delivery_charge=0,
        transaction_uuid=None,
        secret_key="8gBm/:&EnhH.1/q"
    ):
        self.product_code = product_code
        self.success_url = success_url
        self.failure_url = failure_url
        self.amount = amount
        self.tax_amount = tax_amount
        self.total_amount = total_amount
        self.product_service_charge = product_service_charge
        self.product_delivery_charge = product_delivery_charge
        self.transaction_uuid = transaction_uuid
        self.secret_key = secret_key
        self.signature = ""

    # ✅ Fixed signature method using instance attributes
    def generate_signature(self):
        message = f"total_amount={self.total_amount},transaction_uuid={self.transaction_uuid},product_code={self.product_code}"
        hmac_sha256 = hmac.new(self.secret_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256)
        digest = hmac_sha256.digest()
        self.signature = base64.b64encode(digest).decode("utf-8")
        return self.signature

    # ✅ Generate hidden input fields for the form
    def generate_form(self):
        self.generate_signature()  # ensure signature is generated
        fields = {
            "amount": self.amount,
            "tax_amount": self.tax_amount,
            "total_amount": self.total_amount,
            "transaction_uuid": self.transaction_uuid,
            "product_code": self.product_code,
            "product_service_charge": self.product_service_charge,
            "product_delivery_charge": self.product_delivery_charge,
            "success_url": self.success_url,
            "failure_url": self.failure_url,
            "signed_field_names": "total_amount,transaction_uuid,product_code",
            "signature": self.signature,
        }

        form_html = ""
        for key, value in fields.items():
            form_html += f'<input type="hidden" name="{key}" value="{value}">\n'
        return form_html


# import hmac
# import hashlib

# class EsewaPayment:
#     def __init__(
#         self,
#         product_code="EPAYTEST",
#         success_url="http://localhost:5000/success/",
#         failure_url="http://localhost:5000/failure/",
#         amount=0,
#         tax_amount=0,
#         total_amount=0,
#         product_service_charge=0,
#         product_delivery_charge=0,
#         transaction_uuid=None,
#         secret_key="8gBm/:&EnhH.1/q"
#     ):
#         self.product_code = product_code
#         self.success_url = success_url
#         self.failure_url = failure_url
#         self.amount = amount
#         self.tax_amount = tax_amount
#         self.total_amount = total_amount
#         self.product_service_charge = product_service_charge
#         self.product_delivery_charge = product_delivery_charge
#         self.transaction_uuid = transaction_uuid
#         self.secret_key = secret_key
#         self.signature = ""

#     def generate_signature(total_amount, transaction_uuid, product_code="EPAYTEST", key="8gBm/:&EnhH.1/q"):
#     # Step 1: Create message string
#         message = f"total_amount={total_amount},transaction_uuid={transaction_uuid},product_code={product_code}"

#         # Step 2: Generate HMAC SHA256 digest (binary)
#         hmac_sha256 = hmac.new(key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256)
#         digest = hmac_sha256.digest()

#         # Step 3: Convert digest to base64 string
#         signature = base64.b64encode(digest).decode("utf-8")

#         return signature
    
    
#     # def create_signature(self):
#     # # This is where you insert values into the required format
#     #     data_string = f"total_amount={self.total_amount},transaction_uuid={self.transaction_uuid},product_code={self.product_code}"
        
#     #     self.signature = hmac.new(
#     #         self.secret_key.encode("utf-8"),
#     #         data_string.encode("utf-8"),
#     #         hashlib.sha256
#     #     ).hexdigest()
#     #     return self.signature

#     def generate_form(self):
#         self.create_signature()
#         fields = {
#             "amount": self.amount,
#             "tax_amount": self.tax_amount,
#             "total_amount": self.total_amount,
#             "transaction_uuid": self.transaction_uuid,
#             "product_code": self.product_code,
#             "product_service_charge": self.product_service_charge,
#             "product_delivery_charge": self.product_delivery_charge,
#             "success_url": self.success_url,
#             "failure_url": self.failure_url,
#             "signed_field_names": "total_amount,transaction_uuid,product_code",
#             "signature": self.signature,
#         }

#         # Return hidden inputs for form
#         form_html = ""
#         for key, value in fields.items():
#             form_html += f'<input type="hidden" name="{key}" value="{value}">\n'
#         return form_html
