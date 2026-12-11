import { schemaTypeLabel } from "../api";
import type { ModelSchema } from "../api";

interface ModelFieldsProps {
  model: string;
  schema: ModelSchema;
}

/**
 * The model's JSON schema as a field list: name, type, description.
 * Shown in the inspector from the result header's Fields link.
 */
export function ModelFields({ model, schema }: ModelFieldsProps) {
  const properties = Object.entries(schema.properties ?? {});
  const required = new Set(schema.required ?? []);
  return (
    <div className="flex flex-col gap-3">
      <div>
        <p className="font-mono text-label text-muted">{model}</p>
        {schema.description !== undefined && <p className="mt-1 text-label text-muted">{schema.description}</p>}
      </div>
      {properties.length === 0 ? (
        <p className="text-label text-muted">The schema lists no fields.</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {properties.map(([name, node]) => (
            <li key={name} className="border-b border-border pb-2 last:border-b-0">
              <p className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-label text-text">{name}</span>
                <span className="text-micro text-muted">{schemaTypeLabel(node)}</span>
                {required.has(name) && <span className="text-micro text-muted">Required</span>}
              </p>
              {node.description !== undefined && (
                <p className="mt-0.5 text-label text-muted">{node.description}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
