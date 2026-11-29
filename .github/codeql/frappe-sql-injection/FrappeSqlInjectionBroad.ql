/**
 * @name SQL query possibly built from user data (Frappe, broad)
 * @description Request data, document fields or stored values that may reach `frappe.db.sql` as part of the query
 *              string. Broader and noisier than the strict queries: triage each alert, dismiss false positives, and
 *              turn real cases into models and tests for the strict queries.
 * @kind path-problem
 * @problem.severity warning
 * @security-severity 5.0
 * @precision low
 * @id paralogic/frappe-sql-injection-broad
 * @tags security external/cwe/cwe-089
 */

import python
import FrappeFlows
import BroadFlow::PathGraph

from BroadFlow::PathNode source, BroadFlow::PathNode sink
where BroadFlow::flowPath(source, sink)
select sink.getNode(), source, sink, "This SQL query may include $@ without escaping.", source.getNode(),
  sourceDescription(source.getNode())
