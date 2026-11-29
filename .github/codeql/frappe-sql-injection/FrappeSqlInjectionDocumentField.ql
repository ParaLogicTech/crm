/**
 * @name SQL query built from document fields (Frappe)
 * @description A document field value, which users can set to any text, that reaches `frappe.db.sql` as part of
 *              the query string, not as a parameter.
 * @kind path-problem
 * @problem.severity error
 * @security-severity 8.8
 * @precision medium
 * @id paralogic/frappe-sql-injection-document-field
 * @tags security external/cwe/cwe-089
 */

import python
import FrappeFlows
import DocumentFlow::PathGraph

from DocumentFlow::PathNode source, DocumentFlow::PathNode sink
where DocumentFlow::flowPath(source, sink)
select sink.getNode(), source, sink, "This SQL query includes $@ without escaping.", source.getNode(),
  "fields of this document"
