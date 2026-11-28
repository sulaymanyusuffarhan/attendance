"use client";

import React, { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, GitBranch, Plus, Archive, BarChart3, Search } from "lucide-react";
import { apiFetch, unwrapList } from "@/lib/api";
import { OrgTreeNode, UserProfile } from "@/lib/types";

interface Props {
  user: UserProfile;
  onOpenUnitAnalytics: (unitId: number) => void;
}

export function OrganizationalExplorerModule({ user, onOpenUnitAnalytics }: Props) {
  const canManageOfficial = user.permissions.includes("org.manage_official_structure");
  const canManageSubdivisions =
    canManageOfficial || user.permissions.includes("org.manage_operational_subdivisions");

  const [tree, setTree] = useState<OrgTreeNode[]>([]);
  const [flatUnits, setFlatUnits] = useState<any[]>([]);
  const [employees, setEmployees] = useState<any[]>([]);
  const [selectedNode, setSelectedNode] = useState<OrgTreeNode | null>(null);
  const [unitAnalytics, setUnitAnalytics] = useState<any>(null);
  const [expandedIds, setExpandedIds] = useState<Set<number>>(new Set());
  const [searchQuery, setSearchQuery] = useState("");
  const [viewMode, setViewMode] = useState<"explorer" | "chart">("explorer");

  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newCode, setNewCode] = useState("");
  const [newName, setNewName] = useState("");
  const [newType, setNewType] = useState("TEAM");
  const [newParent, setNewParent] = useState("");
  const [newHead, setNewHead] = useState("");
  const [newIsOfficial, setNewIsOfficial] = useState(false);
  const [newEffectiveFrom, setNewEffectiveFrom] = useState("2026-11-01");

  const [confirmArchiveNode, setConfirmArchiveNode] = useState<OrgTreeNode | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadStructure() {
    try {
      const [treeRes, flatRes, empRes] = await Promise.all([
        apiFetch<OrgTreeNode[]>("/api/organization/units/tree/"),
        apiFetch("/api/organization/units/?page_size=300"),
        apiFetch("/api/organization/employees/?page_size=300"),
      ]);
      setTree(treeRes);
      setFlatUnits(unwrapList(flatRes));
      setEmployees(unwrapList(empRes));

      // Expand Board & DG automatically
      const initialExpanded = new Set<number>();
      treeRes.forEach((r) => {
        initialExpanded.add(r.id);
        r.children.forEach((c) => initialExpanded.add(c.id));
      });
      setExpandedIds(initialExpanded);
      if (!selectedNode && treeRes[0]?.children?.[0]) {
        selectUnit(treeRes[0].children[0]);
      }
    } catch (err: any) {
      setError(err?.message || "Failed to load organizational hierarchy.");
    }
  }

  async function selectUnit(node: OrgTreeNode) {
    setSelectedNode(node);
    try {
      const stats = await apiFetch(`/api/analytics/overview/?year=2026&month=11&unit_id=${node.id}`);
      setUnitAnalytics(stats);
    } catch {
      setUnitAnalytics(null);
    }
  }

  useEffect(() => {
    loadStructure();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function toggleExpand(id: number) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function handleCreateSubdivision(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/api/organization/units/", {
        method: "POST",
        body: JSON.stringify({
          code: newCode.trim().toUpperCase(),
          name: newName.trim(),
          unit_type: newType,
          parent: newParent ? Number(newParent) : null,
          head_employee: newHead ? Number(newHead) : null,
          is_official_organogram: canManageOfficial ? newIsOfficial : false,
          effective_from: newEffectiveFrom,
        }),
      });
      setShowCreateModal(false);
      setNewCode("");
      setNewName("");
      setMessage("Organizational unit / operational team created successfully.");
      await loadStructure();
    } catch (err: any) {
      setError(err?.message || "Could not create organizational unit.");
    }
  }

  async function handleAssignLeader(unitId: number, headEmployeeId: string) {
    setError(null);
    try {
      await apiFetch(`/api/organization/units/${unitId}/`, {
        method: "PATCH",
        body: JSON.stringify({
          head_employee: headEmployeeId ? Number(headEmployeeId) : null,
        }),
      });
      setMessage("Unit leader / team lead updated.");
      await loadStructure();
    } catch (err: any) {
      setError(err?.message || "Failed to update unit leader.");
    }
  }

  async function handleArchiveConfirmed() {
    if (!confirmArchiveNode) return;
    try {
      await apiFetch(`/api/organization/units/${confirmArchiveNode.id}/archive/`, {
        method: "POST",
      });
      setConfirmArchiveNode(null);
      setMessage(`Archived subdivision '${confirmArchiveNode.name}'.`);
      await loadStructure();
    } catch (err: any) {
      setError(err?.message || "Failed to archive unit.");
    }
  }

  function renderTreeNode(node: OrgTreeNode, depth = 0): React.ReactNode {
    const matchesSearch =
      !searchQuery.trim() ||
      node.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
      node.code.toLowerCase().includes(searchQuery.toLowerCase());
    const childElements = node.children.map((c) => renderTreeNode(c, depth + 1)).filter(Boolean);
    if (!matchesSearch && childElements.length === 0) return null;

    const isExpanded = expandedIds.has(node.id) || Boolean(searchQuery.trim());
    const isSelected = selectedNode?.id === node.id;

    return (
      <div key={node.id}>
        <div
          onClick={() => selectUnit(node)}
          style={{
            display: "flex",
            alignItems: "center",
            gap: 8,
            padding: "8px 10px",
            paddingLeft: `${10 + depth * 20}px`,
            borderRadius: 8,
            cursor: "pointer",
            background: isSelected ? "#dbeafe" : "transparent",
            borderLeft: isSelected ? "3px solid #0b3d91" : "3px solid transparent",
          }}
        >
          {node.children.length > 0 ? (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                toggleExpand(node.id);
              }}
              style={{ border: "none", background: "none", padding: 2, cursor: "pointer" }}
              aria-label="Toggle unit children"
            >
              {isExpanded ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
            </button>
          ) : (
            <span style={{ width: 19 }} />
          )}

          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ fontWeight: isSelected ? 700 : 550, fontSize: 13.2 }}>{node.name}</div>
            <div style={{ fontSize: 11, color: "#64748b", display: "flex", gap: 6, alignItems: "center" }}>
              <span>{node.unit_type}</span>
              <span>•</span>
              <span>{node.is_official_organogram ? "Official Organogram" : "Operational Subdivision"}</span>
              {node.head_employee_name && <span>• Head: {node.head_employee_name}</span>}
            </div>
          </div>

          <span className="chip chip-neutral" title="Distinct aggregated employees">
            {node.aggregated_employee_count}
          </span>
        </div>

        {isExpanded && childElements}
      </div>
    );
  }

  return (
    <div>
      <div className="notice-banner">
        <strong>TBC Institutional &amp; Operational Hierarchy:</strong> Distinguishes the official TBC Organogram (Board → Director General → Directorates, Direct Units &amp; Sections) from flexible operational subsections and teams (e.g., Network &amp; Security Team) without forcing operational teams to alter the official organogram.
      </div>

      {error && <div className="alert-error">{error}</div>}
      {message && <div className="alert-success">{message}</div>}

      <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 10, marginBottom: 16 }}>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            className={`btn btn-sm ${viewMode === "explorer" ? "btn-primary" : "btn-outlined"}`}
            onClick={() => setViewMode("explorer")}
          >
            Hierarchical Explorer &amp; Live Analytics
          </button>
          <button
            className={`btn btn-sm ${viewMode === "chart" ? "btn-primary" : "btn-outlined"}`}
            onClick={() => setViewMode("chart")}
          >
            Visual Organogram Chart
          </button>
        </div>

        {canManageSubdivisions && (
          <button
            className="btn btn-primary btn-sm"
            onClick={() => {
              if (selectedNode) setNewParent(String(selectedNode.id));
              setShowCreateModal(true);
            }}
          >
            <Plus size={14} /> Create Operational Subsection / Team
          </button>
        )}
      </div>

      {viewMode === "chart" ? (
        <div className="md-card">
          <h3 className="md-card-title" style={{ marginBottom: 14 }}>
            Tanzania Broadcasting Corporation — Official Organogram &amp; Operational Teams
          </h3>
          {tree.map((board) => (
            <div key={board.id} style={{ textAlign: "center" }}>
              <div style={{ display: "inline-block", padding: "10px 22px", background: "#0b3d91", color: "#fff", borderRadius: 10, fontWeight: 700 }}>
                {board.name}
              </div>
              {board.children.map((dg) => (
                <div key={dg.id} style={{ marginTop: 16 }}>
                  <div style={{ fontSize: 18, color: "#64748b" }}>↓</div>
                  <div style={{ display: "inline-block", padding: "10px 22px", background: "#1e40af", color: "#fff", borderRadius: 10, fontWeight: 700, marginBottom: 18 }}>
                    {dg.name} ({dg.aggregated_employee_count} Staff)
                  </div>
                  <div
                    style={{
                      display: "grid",
                      gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))",
                      gap: 12,
                      textAlign: "left",
                    }}
                  >
                    {dg.children.map((dir) => (
                      <div
                        key={dir.id}
                        className="md-card"
                        style={{ padding: 14, borderTop: `3px solid ${dir.unit_type === "DIRECTORATE" ? "#0b3d91" : "#0f766e"}` }}
                      >
                        <div style={{ fontSize: 10.5, fontWeight: 700, color: "#475569" }}>{dir.unit_type}</div>
                        <div style={{ fontWeight: 700, fontSize: 13.5, margin: "3px 0 8px" }}>{dir.name}</div>
                        {dir.children.map((sec) => {
                          const renderSubtree = (sub: OrgTreeNode, level = 0): React.ReactNode => (
                            <div
                              key={sub.id}
                              style={{
                                marginLeft: 10 + level * 10,
                                marginTop: 4,
                                padding: "4px 8px",
                                background: sub.is_official_organogram ? "#eff6ff" : "#fffbeb",
                                borderLeft: `2px solid ${sub.is_official_organogram ? "#2563eb" : "#d97706"}`,
                                borderRadius: 5,
                                fontSize: 11.5,
                              }}
                            >
                              <div style={{ fontWeight: 600, color: sub.is_official_organogram ? "#1e3a8a" : "#92400e" }}>
                                ↳ {sub.name} ({sub.unit_type})
                              </div>
                              <div style={{ fontSize: 10.5, color: "#475569" }}>
                                {sub.head_employee_name ? `Team Lead / Head: ${sub.head_employee_name}` : "Team Lead: Unassigned"} • {sub.aggregated_employee_count} staff
                              </div>
                              {sub.children.map((ch) => renderSubtree(ch, level + 1))}
                            </div>
                          );
                          return (
                            <div key={sec.id} style={{ padding: "6px 8px", background: "#f8fafc", borderRadius: 6, marginBottom: 6, fontSize: 12 }}>
                              <div><strong>{sec.name}</strong></div>
                              {sec.head_employee_name && (
                                <div style={{ fontSize: 11, color: "#475569" }}>Manager: {sec.head_employee_name}</div>
                              )}
                              {sec.children.map((tm) => renderSubtree(tm, 0))}
                            </div>
                          );
                        })}
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          ))}
        </div>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(340px, 1fr) minmax(380px, 1.3fr)", gap: 18 }}>
          {/* Left Tree Explorer */}
          <div className="md-card">
            <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 12 }}>
              <Search size={15} color="#64748b" />
              <input
                type="text"
                placeholder="Search directorate, unit, section or team..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                style={{ flex: 1, padding: "7px 10px", borderRadius: 8, border: "1px solid #cbd5e1", fontSize: 13 }}
              />
            </div>
            <div style={{ maxHeight: 620, overflowY: "auto" }}>
              {tree.map((root) => renderTreeNode(root))}
            </div>
          </div>

          {/* Right Unit Detail & Live Attendance Analytics */}
          <div className="md-card">
            {selectedNode ? (
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, marginBottom: 14 }}>
                  <div>
                    <div style={{ display: "flex", gap: 6, marginBottom: 6 }}>
                      <span className="chip chip-info">{selectedNode.unit_type}</span>
                      <span className={selectedNode.is_official_organogram ? "chip chip-success" : "chip chip-warning"}>
                        {selectedNode.is_official_organogram ? "Official Organogram" : "Operational Subdivision"}
                      </span>
                    </div>
                    <h3 style={{ margin: 0, fontSize: 18 }}>{selectedNode.name}</h3>
                    <div style={{ fontSize: 12, color: "#64748b" }}>Code: <code>{selectedNode.code}</code></div>
                  </div>
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      className="btn btn-tonal btn-sm"
                      onClick={() => onOpenUnitAnalytics(selectedNode.id)}
                    >
                      <BarChart3 size={13} /> Full Analytics
                    </button>
                    {canManageSubdivisions && !selectedNode.is_official_organogram && (
                      <button
                        className="btn btn-danger btn-sm"
                        onClick={() => setConfirmArchiveNode(selectedNode)}
                      >
                        <Archive size={13} /> Archive
                      </button>
                    )}
                  </div>
                </div>

                <div style={{ background: "#f8fafc", padding: 12, borderRadius: 10, marginBottom: 16 }}>
                  <label style={{ display: "block", fontSize: 12, fontWeight: 600, marginBottom: 5 }}>
                    {selectedNode.unit_type === "TEAM" || selectedNode.unit_type === "SUBSECTION"
                      ? "Assigned Team Lead (Automatically Scopes TEAM_LEAD Role)"
                      : "Assigned Director / Unit Head / Section Manager"}
                  </label>
                  {canManageSubdivisions ? (
                    <select
                      value={selectedNode.head_employee || ""}
                      onChange={(e) => handleAssignLeader(selectedNode.id, e.target.value)}
                      style={{ width: "100%", padding: "7px 10px", borderRadius: 8, border: "1px solid #cbd5e1" }}
                    >
                      <option value="">-- Unassigned --</option>
                      {employees.map((emp) => (
                        <option key={emp.id} value={emp.id}>
                          {emp.full_name} ({emp.personnel_no}) — {emp.job_title}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <div style={{ fontSize: 13.5, fontWeight: 600, color: "#0b3d91" }}>
                      {selectedNode.head_employee_name || "Unassigned"}
                    </div>
                  )}
                </div>

                <h4 style={{ margin: "0 0 10px", fontSize: 14 }}>
                  Aggregated Unit Attendance Summary (Nov 2026 — Distinct Descendants)
                </h4>
                <div className="kpi-grid">
                  <div className="kpi-card">
                    <div className="kpi-label">Total Assigned Staff</div>
                    <div className="kpi-value">{unitAnalytics?.kpis?.total_assigned_employees ?? selectedNode.aggregated_employee_count}</div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Biometric Rows</div>
                    <div className="kpi-value">{unitAnalytics?.kpis?.biometric_records_received ?? 0}</div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Official Duty / Leave</div>
                    <div className="kpi-value">
                      {(unitAnalytics?.kpis?.employees_on_official_duty ?? 0) +
                        (unitAnalytics?.kpis?.employees_on_approved_leave ?? 0)}
                    </div>
                  </div>
                  <div className="kpi-card">
                    <div className="kpi-label">Pending Verification</div>
                    <div className="kpi-value">{unitAnalytics?.kpis?.employees_with_pending_verification ?? 0}</div>
                  </div>
                </div>

                {(unitAnalytics?.drilldown_employees || []).length > 0 && (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Personnel No.</th>
                          <th>Employee</th>
                          <th>Sub-Unit</th>
                          <th>On-Time</th>
                          <th>Duty</th>
                          <th>Pending</th>
                        </tr>
                      </thead>
                      <tbody>
                        {unitAnalytics.drilldown_employees.slice(0, 12).map((e: any) => (
                          <tr key={e.employee_id}>
                            <td><code>{e.personnel_no}</code></td>
                            <td><strong>{e.full_name}</strong></td>
                            <td>{e.unit_name}</td>
                            <td>{e.on_time_days}</td>
                            <td>{e.official_duty_days}</td>
                            <td>{e.pending_reviews}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            ) : (
              <p style={{ color: "#64748b" }}>Select an organizational unit from the hierarchy to view its details.</p>
            )}
          </div>
        </div>
      )}

      {/* Create Operational Subdivision / Official Unit Modal */}
      {showCreateModal && (
        <div className="modal-backdrop">
          <form className="modal-panel" onSubmit={handleCreateSubdivision}>
            <h3 style={{ marginTop: 0, display: "flex", alignItems: "center", gap: 8 }}>
              <GitBranch size={18} color="#0b3d91" /> Create Subdivision / Team
            </h3>
            <p style={{ fontSize: 12.5, color: "#475569" }}>
              Operational subsections and teams nest beneath existing TBC sections or teams to any depth without altering the official organogram.
            </p>
            <div className="form-grid" style={{ marginBottom: 14 }}>
              <div className="field">
                <label>Unit / Team Code</label>
                <input value={newCode} onChange={(e) => setNewCode(e.target.value)} placeholder="e.g. TEAM-DEVOPS" required />
              </div>
              <div className="field">
                <label>Unit / Team Name</label>
                <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="e.g. Cloud & DevOps Team" required />
              </div>
              <div className="field">
                <label>Hierarchy Type</label>
                <select value={newType} onChange={(e) => setNewType(e.target.value)}>
                  <option value="TEAM">Operational Team</option>
                  <option value="SUBSECTION">Operational Subsection</option>
                  {canManageOfficial && (
                    <>
                      <option value="SECTION">Official Section</option>
                      <option value="UNIT">Official Independent Unit</option>
                      <option value="DIRECTORATE">Official Directorate</option>
                    </>
                  )}
                </select>
              </div>
              <div className="field">
                <label>Parent Organizational Unit</label>
                <select value={newParent} onChange={(e) => setNewParent(e.target.value)} required>
                  <option value="">Select Parent Unit...</option>
                  {flatUnits.map((u) => (
                    <option key={u.id} value={u.id}>{u.name} ({u.code})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Team Lead / Unit Head (Optional)</label>
                <select value={newHead} onChange={(e) => setNewHead(e.target.value)}>
                  <option value="">-- Assign Later --</option>
                  {employees.map((emp) => (
                    <option key={emp.id} value={emp.id}>{emp.full_name} ({emp.personnel_no})</option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label>Effective Date</label>
                <input type="date" value={newEffectiveFrom} onChange={(e) => setNewEffectiveFrom(e.target.value)} required />
              </div>
            </div>
            {canManageOfficial && (
              <label style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 13, marginBottom: 16 }}>
                <input type="checkbox" checked={newIsOfficial} onChange={(e) => setNewIsOfficial(e.target.checked)} />
                Part of Official TBC Organogram (leave unchecked for operational subdivisions/teams)
              </label>
            )}
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button type="button" className="btn btn-outlined" onClick={() => setShowCreateModal(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create Unit</button>
            </div>
          </form>
        </div>
      )}

      {/* Confirmation Dialog for Archiving Subdivision */}
      {confirmArchiveNode && (
        <div className="modal-backdrop">
          <div className="modal-panel" style={{ maxWidth: 440 }}>
            <h3 style={{ marginTop: 0 }}>Confirm Archive Subdivision</h3>
            <p style={{ fontSize: 13.5, color: "#475569" }}>
              Archive operational subdivision <strong>{confirmArchiveNode.name}</strong>? Historical attendance and assignment records will remain intact.
            </p>
            <div style={{ display: "flex", justifyContent: "flex-end", gap: 8 }}>
              <button className="btn btn-outlined" onClick={() => setConfirmArchiveNode(null)}>Cancel</button>
              <button className="btn btn-danger" onClick={handleArchiveConfirmed}>Confirm Archive</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
