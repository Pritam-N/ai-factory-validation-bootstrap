{{- define "aifv.name" -}}
ai-factory-validation
{{- end -}}

{{- define "aifv.validationNamespace" -}}
{{- .Values.namespace.validation -}}
{{- end -}}

{{- define "aifv.argoNamespace" -}}
{{- .Values.namespace.argo -}}
{{- end -}}

{{- define "aifv.saName" -}}
ai-factory-validation-sa
{{- end -}}
