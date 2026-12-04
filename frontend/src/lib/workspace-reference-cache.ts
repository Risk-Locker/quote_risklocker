"use client";

import { api } from "./api";

const CACHE_TTL_MS = 5 * 60 * 1000;

interface CacheEntry<T> {
  data?: T;
  fetchedAt: number;
  promise?: Promise<T>;
}

const store: {
  companies?: CacheEntry<Array<{ id: string; name: string }>>;
  publishedTemplates?: CacheEntry<any[]>;
  benefitConcepts?: CacheEntry<any[]>;
} = {};

function getFreshOrFetch<T>(
  key: "companies" | "publishedTemplates" | "benefitConcepts",
  fetcher: () => Promise<T>,
): Promise<T> {
  const existing = store[key] as CacheEntry<T> | undefined;
  const now = Date.now();
  if (existing?.data !== undefined && now - existing.fetchedAt < CACHE_TTL_MS) {
    return Promise.resolve(existing.data);
  }
  if (existing?.promise) {
    return existing.promise;
  }
  const entry: CacheEntry<T> = { fetchedAt: 0 };
  const promise = fetcher()
    .then((data) => {
      entry.data = data;
      entry.fetchedAt = Date.now();
      entry.promise = undefined;
      return data;
    })
    .catch((err) => {
      entry.promise = undefined;
      if (store[key] === entry) {
        delete store[key];
      }
      throw err;
    });
  entry.promise = promise;
  (store as Record<string, CacheEntry<unknown>>)[key] = entry;
  return promise;
}

export function getCompaniesCached(): Promise<Array<{ id: string; name: string }>> {
  return getFreshOrFetch("companies", async () => {
    const res = await api<{ companies: { items: Array<{ id: string; name: string }> } }>("/business/companies?page_size=100");
    return res.companies?.items || [];
  });
}

export function getPublishedTemplatesCached<T = any>(
  endpoint = "/business/templates/published",
): Promise<T[]> {
  return getFreshOrFetch("publishedTemplates", async () => {
    const res = await api<{ templates: T[] }>(endpoint);
    return res.templates || [];
  });
}

export function getBenefitConceptsCached<T = any>(): Promise<T[]> {
  return getFreshOrFetch("benefitConcepts", async () => {
    const res = await api<{ benefit_concepts: { items: T[] } }>("/business/benefit-concepts?page=1&page_size=100");
    return res.benefit_concepts?.items || [];
  });
}

export function clearWorkspaceReferenceCache(): void {
  delete store.companies;
  delete store.publishedTemplates;
  delete store.benefitConcepts;
}
