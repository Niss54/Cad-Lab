// Cad-Lab AutoCAD .NET Diagnostic Plugin Skeleton
// Build inside Visual Studio / .NET SDK referencing AcCoreMgd.dll, AcDbMgd.dll, AcMgd.dll.
// Command: CADLAB_PROFILE (read-only entity/layer/block/hatch/origin report as JSON).

using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Runtime;

namespace CadLab.AutoCadPlugin
{
    public class PerfCommands
    {
        [CommandMethod("CADLAB_PROFILE")]
        public void ProfileActiveDrawing()
        {
            var doc = Application.DocumentManager.MdiActiveDocument;
            if (doc == null) return;
            var db = doc.Database;
            var counts = new Dictionary<string, int>();
            int total = 0;

            using (var tr = db.TransactionManager.StartTransaction())
            {
                var bt = (BlockTable)tr.GetObject(db.BlockTableId, OpenMode.ForRead);
                var ms = (BlockTableRecord)tr.GetObject(bt[BlockTableRecord.ModelSpace], OpenMode.ForRead);
                foreach (ObjectId id in ms)
                {
                    var name = id.ObjectClass.DxfName;
                    counts[name] = counts.TryGetValue(name, out var c) ? c + 1 : 1;
                    total++;
                }
                tr.Commit();
            }

            var report = new
            {
                drawing = Path.GetFileName(doc.Name),
                read_only = true,
                modelspace_entities = total,
                entity_counts = counts
            };
            var outPath = Path.Combine(Path.GetTempPath(), "cadlab_dwg_profile.json");
            File.WriteAllText(outPath, JsonSerializer.Serialize(report, new JsonSerializerOptions { WriteIndented = true }));
            doc.Editor.WriteMessage($"\n[Cad-Lab] Profile written to {outPath}\n");
        }
    }
}
