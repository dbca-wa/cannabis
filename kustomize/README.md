# Cannabis Kubernetes Kustomize Configuration

Declarative management of the Cannabis Kubernetes objects (namespace
`cannabis`) using Kustomize.

## Structure

```
kustomize/
├── base/                     # Shared resources
│   ├── configmap.yaml        # Non-secret settings
│   ├── deployment.yaml       # Backend and frontend containers in one pod
│   ├── deployment_hpa.yaml   # Horizontal Pod Autoscaler
│   ├── networkpolicy.yaml    # Allowed traffic in and out of the pods
│   ├── service.yaml
│   └── kustomization.yaml
└── overlays/
    ├── prod/                 # Production (cannabis.dbca.wa.gov.au)
    └── test/                 # Staging (cannabis-test.dbca.wa.gov.au)
```

Each overlay adds the ingress and a pod disruption budget, patches the
deployment, autoscaler and service for its environment, and sets the image
tags. Files are stored in Azure Blob Storage through the app's storage
settings, so there are no persistent volumes.

## Secrets

The overlays do not generate secrets. The application secrets
(`cannabis-env-test`, `cannabis-env-prod`) are managed in Rancher, so applying
an overlay never overwrites them. See `backend/.env.example` for the variables
the application reads.

After changing a secret in Rancher, restart the deployment so the pods pick up
the new values:

```bash
kubectl rollout restart deployment/cannabis-deployment-test --namespace cannabis
```

## Prince Licence

Each overlay builds the `prince2-license` ConfigMap from a `license.dat` file
in the overlay directory. The file is not committed and must be present before
an overlay can be built or applied.

## Review and Apply

```bash
# Review the generated manifests
kubectl kustomize kustomize/overlays/test/

# Show what applying would change in the cluster
kubectl diff -k kustomize/overlays/test/

# Apply
kubectl apply -k kustomize/overlays/test/
```

Use `kustomize/overlays/prod/` for production.

## Image Tags

The test overlay uses the `test` tag, which the staging workflow rebuilds on
every push to `staging`; restart the deployment to pull the new image. When a
version is tagged, the release workflow builds the images, updates the tags in
`kustomize/overlays/prod/kustomization.yaml` on `main` and resets `staging` to
`main`. The cluster is not updated automatically: apply the overlay once the
workflow has finished.
