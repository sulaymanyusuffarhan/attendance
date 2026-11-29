"use client";

import React, { useEffect, useMemo, useState } from "react";
import { ChevronLeft, ChevronRight, ChevronsLeft, ChevronsRight } from "lucide-react";

export interface TablePaginationProps {
  totalCount: number;
  page: number;
  pageSize: number;
  onPageChange: (nextPage: number) => void;
  onPageSizeChange?: (nextPageSize: number) => void;
  pageSizeOptions?: number[];
  itemLabel?: string;
}

export function TablePagination({
  totalCount,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  pageSizeOptions = [10, 25, 50, 100],
  itemLabel = "records",
}: TablePaginationProps) {
  const totalPages = Math.max(1, Math.ceil(totalCount / Math.max(1, pageSize)));
  const safePage = Math.min(Math.max(1, page), totalPages);
  const startIdx = totalCount === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endIdx = Math.min(totalCount, safePage * pageSize);

  const visiblePages = useMemo(() => {
    const pages: number[] = [];
    const windowRadius = 2;
    const start = Math.max(1, safePage - windowRadius);
    const end = Math.min(totalPages, safePage + windowRadius);
    for (let p = start; p <= end; p += 1) {
      pages.push(p);
    }
    return pages;
  }, [safePage, totalPages]);

  return (
    <div
      style={{
        display: "flex",
        flexWrap: "wrap",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 12,
        marginTop: 12,
        paddingTop: 10,
        borderTop: "1px solid #e2e8f0",
        fontSize: 12.5,
        color: "#475569",
      }}
    >
      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <span>
          Showing <strong>{startIdx}</strong>–<strong>{endIdx}</strong> of{" "}
          <strong>{totalCount}</strong> {itemLabel}
        </span>
        {onPageSizeChange && (
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12 }}>
            <span>Rows per page:</span>
            <select
              value={pageSize}
              onChange={(e) => {
                onPageSizeChange(Number(e.target.value));
              }}
              style={{
                padding: "4px 8px",
                borderRadius: 6,
                border: "1px solid #cbd5e1",
                fontSize: 12,
                background: "#fff",
              }}
            >
              {pageSizeOptions.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
        <button
          type="button"
          className="btn btn-outlined btn-sm"
          disabled={safePage <= 1}
          onClick={() => onPageChange(1)}
          title="First page"
          style={{ padding: "4px 8px" }}
        >
          <ChevronsLeft size={14} />
        </button>
        <button
          type="button"
          className="btn btn-outlined btn-sm"
          disabled={safePage <= 1}
          onClick={() => onPageChange(safePage - 1)}
          title="Previous page"
          style={{ padding: "4px 8px" }}
        >
          <ChevronLeft size={14} /> Prev
        </button>

        {visiblePages[0] > 1 && (
          <>
            <button
              type="button"
              className="btn btn-outlined btn-sm"
              onClick={() => onPageChange(1)}
              style={{ padding: "4px 9px" }}
            >
              1
            </button>
            {visiblePages[0] > 2 && <span style={{ padding: "0 4px" }}>…</span>}
          </>
        )}

        {visiblePages.map((p) => (
          <button
            key={p}
            type="button"
            className={p === safePage ? "btn btn-primary btn-sm" : "btn btn-outlined btn-sm"}
            onClick={() => onPageChange(p)}
            style={{ padding: "4px 9px", minWidth: 30 }}
          >
            {p}
          </button>
        ))}

        {visiblePages[visiblePages.length - 1] < totalPages && (
          <>
            {visiblePages[visiblePages.length - 1] < totalPages - 1 && (
              <span style={{ padding: "0 4px" }}>…</span>
            )}
            <button
              type="button"
              className="btn btn-outlined btn-sm"
              onClick={() => onPageChange(totalPages)}
              style={{ padding: "4px 9px" }}
            >
              {totalPages}
            </button>
          </>
        )}

        <button
          type="button"
          className="btn btn-outlined btn-sm"
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(safePage + 1)}
          title="Next page"
          style={{ padding: "4px 8px" }}
        >
          Next <ChevronRight size={14} />
        </button>
        <button
          type="button"
          className="btn btn-outlined btn-sm"
          disabled={safePage >= totalPages}
          onClick={() => onPageChange(totalPages)}
          title="Last page"
          style={{ padding: "4px 8px" }}
        >
          <ChevronsRight size={14} />
        </button>
      </div>
    </div>
  );
}

export function useClientPagination<T>(items: T[], defaultPageSize = 25) {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(defaultPageSize);

  const totalCount = items.length;
  const totalPages = Math.max(1, Math.ceil(totalCount / Math.max(1, pageSize)));

  useEffect(() => {
    if (page > totalPages) {
      setPage(totalPages);
    }
  }, [page, totalPages]);

  const safePage = Math.min(Math.max(1, page), totalPages);
  const pagedItems = useMemo(() => {
    const start = (safePage - 1) * pageSize;
    return items.slice(start, start + pageSize);
  }, [items, safePage, pageSize]);

  function handlePageSizeChange(nextSize: number) {
    setPageSize(nextSize);
    setPage(1);
  }

  return {
    page: safePage,
    pageSize,
    totalCount,
    pagedItems,
    setPage,
    setPageSize: handlePageSizeChange,
  };
}
