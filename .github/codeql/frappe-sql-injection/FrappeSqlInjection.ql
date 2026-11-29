/**
 * @name SQL query built from request data (Frappe)
 * @description Request data that reaches `frappe.db.sql` as part of the query string, not as a parameter.
 * @kind path-problem
 * @problem.severity error
 * @security-severity 8.8
 * @precision high
 * @id paralogic/frappe-sql-injection
 * @tags security external/cwe/cwe-089
 */

import python
import FrappeFlows
import RequestFlow::PathGraph

from RequestFlow::PathNode source, RequestFlow::PathNode sink
where RequestFlow::flowPath(source, sink)
select sink.getNode(), source, sink, "This SQL query includes $@ without escaping.", source.getNode(),
  "request data"
