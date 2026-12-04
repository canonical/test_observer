// SPDX-FileCopyrightText: Copyright 2026 Canonical Ltd.
// SPDX-License-Identifier: Apache-2.0
import { error } from "@sveltejs/kit";
import { findFamilyByName } from "$lib/families";
import { parseArtefactId } from "$lib/utils/artefact-filters";
import type { PageLoad } from "./$types";

export const load: PageLoad = async ({ parent, params }) => {
  const { artefactFamilies } = await parent();
  if (artefactFamilies === null) {
    error(503, "Unable to load artefact families");
  }
  const family = findFamilyByName(artefactFamilies, params.family);
  const artefactId = parseArtefactId(params.artefactId);
  const reviewId = parseArtefactId(params.reviewId);
  const auditId = parseArtefactId(params.auditId);
  if (!family || artefactId === null || reviewId === null || auditId === null)
    error(404, "Changelog entry not found");
  return { family, artefactId, reviewId, auditId };
};
