from fastapi import FastAPI

app = FastAPI(
    title="FreightAI",
    description="AI-powered transport document intelligence",
    version="0.1.0"
)


@app.get("/")
def home():
    return {
        "message": "FreightAI is running",
        "version": "0.1.0"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }