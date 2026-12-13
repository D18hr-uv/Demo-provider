"""`python -m app.sample_product` (`make dev-sample`): serves the sample product locally."""

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.sample_product.app:app",
        host="127.0.0.1",
        port=int(os.environ.get("SAMPLE_PRODUCT_PORT", "8300")),
        log_level="warning",
    )
