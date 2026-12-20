import { OpsTemplatePreview } from "@/features/ops/template-preview"

export default async function OpsTemplateDetailPage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = await params
  return <OpsTemplatePreview templateId={id} />
}
