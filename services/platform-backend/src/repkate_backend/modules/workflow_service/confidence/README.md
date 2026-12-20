# workflow/confidence

**Capability:** quality / reputation signals — event-driven confidence scoring for workflow artifacts. One job; own worker + tables; failure is bulkheaded from the rest of the domain.

- **Imports:** definition (workflow types) only.  **Ports:** confidence read/write.
- **Tables:** confidence_record.  **Workers:** ConfidenceSignalWorker (consumes signal events).
